"""R8: the chat reads the Salesforce mirror against a real Postgres (WS-MIR
MIR-4, task 4709, ``crm_connectors.md`` §7.4).

The tools are ``orchestrator/mirror_tools.py``, and the read is
``gateway/crm_sync/salesforce_mirror_read.py``. Each test calls the real
tools, the real reader, the real store and the real tenant session, as the
NON-privileged role of the phase-4 rehearsal (no superuser, no BYPASSRLS),
under FORCE ROW LEVEL SECURITY. The data is the dev seed of MR18
(``scripts/dev_seed_salesforce_mirror.py``), which this suite runs too. No
test reaches a network.

| Row | Tests |
|---|---|
| MR4 | ``test_mr4_each_refusal_is_the_one_not_found_text``, ``test_mr4_a_disconnect_between_two_calls_is_not_found``, ``test_mr4_a_row_to_reconnect_gives_the_reconnect_text`` |
| MR5 | ``test_mr5_another_source_gives_the_reconnect_text_and_no_record`` (four cases) |
| MR6 | ``test_mr6_a_zoho_row_under_the_module_name_never_shows`` |
| MR7 | ``test_mr7_filters_bind_their_keys_and_values`` |
| MR9 | ``test_mr9_a_1_mib_value_never_reaches_the_model_whole``, ``test_mr9_postgres_cuts_each_value_before_python``, ``test_mr9_non_ascii_pages_are_never_empty_and_page_to_the_end`` |
| MR10 | ``test_mr10_pages_over_equal_times_give_each_record_once`` |
| MR11 | ``test_mr11_a_count_is_exact_with_the_largest_groups_and_the_rest``, ``test_mr11_a_timeout_gives_the_narrow_text`` |
| CAPS-4 sum | ``test_caps4_a_sum_is_exact_and_server_side`` |
| CAPS-4 currency | ``test_caps4_a_sum_of_two_currencies_groups_by_currency`` |
| DATA-3c average | ``test_data3c_an_average_is_exact_and_server_side`` |
| DATA-3c currency | ``test_data3c_an_average_of_two_currencies_groups_by_currency`` |
| DATA-3c grant | ``test_data3c_no_grant_and_org_b_get_no_average`` |
| DATA-3e number rule | ``test_data3e_the_mirror_reads_a_number_by_the_rule_of_the_dataset_store`` |
| MR13 | ``test_mr13_org_b_sees_no_row_field_or_count_of_org_a`` |
| MR18 | ``test_mr18_the_seed_answers_the_demo_question`` (the data half; the dev_up run is manual) |

The mutation that breaks each security row:

- MR4: let ``_granted_row`` skip ``routes.granted`` or the status check.
- MR5: let ``_open`` skip the compare of ``stored_source`` with ``sealed_source``.
- MR6: drop ``r.ext_source = 'salesforce'`` from ``_COUNT_SQL``, or
  ``f.source = 'salesforce'`` from ``_DEFS_SQL``.
- MR11: drop ``TIMEOUT_SQL`` from ``_open``.
- MR13: let ``mirror_tools._caller`` take an org that is not the run's.
- DATA-3c: let ``check_average_field`` skip the currency check, take a text
  field, or let ``count_records`` skip ``_open`` for the average. Drop the
  shape test of ``_SUM_PART`` (``jsonb_casts.number_of``).
- DATA-3e: put a second pattern in ``_SUM_PART``, such as the old CAPS-4
  ``SUM_SHAPE``. The values of the five changed cases then count by it.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import asyncio
import importlib.util
import json
import re
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("agent_framework", reason="agent_framework not installed")
pytest.importorskip("gateway.crm_sync.salesforce_mirror_read", reason="gateway not installed")

import structlog
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_reset_r8 import ALL as CRM_TABLES
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

ROOT = Path(__file__).resolve().parents[2]
ADMIN = "admin@mirror-chat-r8.test"
ADMIN_PERMS = ["integrations:use:*", "integrations:manage"]
_TABLES = (*CRM_TABLES, "integration_connections")


def _seed_module() -> Any:
    spec = importlib.util.spec_from_file_location(
        "dev_seed_salesforce_mirror", ROOT / "scripts" / "dev_seed_salesforce_mirror.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SEED = _seed_module()


@pytest.fixture
def mr(promoted, monkeypatch):
    """The four flags on, a key for the blob, and the rows cleaned after."""
    import acb_llm.key_store as key_store
    from acb_common import get_settings

    settings = get_settings()
    for name, value in {
        "api_connections_orgs": "*", "api_chat_orgs": "*", "connected_systems_orgs": "*",
        "salesforce_mirror_orgs": "*", "acb_master_key": "mirror-chat-r8-master-key-blob",
    }.items():
        monkeypatch.setattr(settings, name, value, raising=False)
    monkeypatch.setattr(key_store, "_store", None)
    yield promoted
    with promoted.admin_engine.begin() as c:
        for org in (promoted.org_a, promoted.org_b):
            for table in _TABLES:
                c.execute(text(f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)"),
                          {"o": org})


def _dsn(p: Any) -> str:
    return p.app_url.render_as_string(hide_password=False)


def _assert_non_priv(app_eng: Any) -> None:
    with app_eng.connect() as c:
        role = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")).first()
    assert role is not None and not role[0] and not role[1]


async def _seed(p: Any, org: str) -> dict[str, int]:
    async with tenant_engine_scope(_dsn(p)):
        return await SEED.seed(org, member=ADMIN)


async def _tool(p: Any, org: str, name: str, *, perms: list[str] | None = None,
                **args: Any) -> str:
    """One call of the tool *name*, bound to *org* and the admin, as a run
    binds it."""
    from acb_auth import build_access
    from acb_common import bind_run_context, clear_run_context
    from acb_common.db import bind_tenant, clear_tenant, release_tenant
    from orchestrator import mirror_tools

    binding = mirror_tools.Binding(org=org, member=ADMIN,
                                   has=build_access(perms or ADMIN_PERMS).has)
    tools = {t.name: t for t in mirror_tools.build_tools(binding)}
    clear_tenant()
    token = bind_tenant(org)
    bind_run_context(user=ADMIN, member_verified=True)
    try:
        async with tenant_engine_scope(_dsn(p)):
            return await asyncio.wait_for(tools[name].func(**args), timeout=30)
    finally:
        clear_run_context()
        release_tenant(token)


_BLOCK = re.compile(r"<<<TOOL DATA ([0-9a-f]+)>>>\n(.*)\n<<<END TOOL DATA \1>>>", re.DOTALL)


def _body(answer: str) -> dict[str, Any]:
    found = _BLOCK.search(answer)
    assert found is not None, answer[:300]
    return json.loads(found.group(2))


def _q(p: Any, sql: str, **params: Any) -> list[Any]:
    with p.admin_engine.begin() as c:
        return c.execute(text(sql), params).all() if sql.lstrip().upper().startswith(
            "SELECT") else [c.execute(text(sql), params)]


async def _set_status(p: Any, org: str, status: str) -> None:
    _q(p, "UPDATE integration_connections SET status = :s WHERE organization_id = "
          "CAST(:o AS uuid) AND provider = 'api:salesforce'", s=status, o=org)


async def _reseal(p: Any, org: str, **meta: str) -> None:
    """Seal the row of *org* again with *meta* over the seed's meta. A key
    with the value "" goes."""
    import dataclasses

    from acb_common.db import tenant_session
    from gateway.connections import store

    async with tenant_engine_scope(_dsn(p)), tenant_session(org) as db:
        row = await store.get(db, org, "api:salesforce", "integrations")
        old = await store.load_credential_locked(db, org, row.id)
        merged = {**old.provider_meta, **meta}
        new = dataclasses.replace(old, provider_meta={k: v for k, v in merged.items() if v})
        await store.update_tokens(db, org, row.id, new)


# ── MR18 (the data half) ────────────────────────────────────────────────────


async def test_mr18_the_seed_answers_the_demo_question(mr, app_engine) -> None:
    """The seed writes 3 objects. "How many open opportunities do we have in
    Salesforce, by stage?" gives the seed counts, and names Salesforce and
    the time of the copy."""
    from orchestrator import mirror_tools

    _assert_non_priv(app_engine)
    assert await _seed(mr, mr.org_a) == {"Account": 5, "Contact": 6, "Opportunity": 12}
    assert await _seed(mr, mr.org_a) == {"Account": 5, "Contact": 6, "Opportunity": 12}, \
        "a second seed gives the same data"
    found = await _tool(mr, mr.org_a, mirror_tools.FIND_TOOL, source="salesforce",
                        words="opportunities stage")
    body = _body(found)
    assert body["objects"][0]["object"] == "Opportunity"
    assert {"StageName", "IsClosed"} <= {f["key"] for f in body["objects"][0]["fields"]}
    answer = await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, source="salesforce",
                         object="Opportunity", group_by="StageName",
                         filters=[{"field": "IsClosed", "op": "eq", "value": "false"}])
    body = _body(answer)
    assert body["count"] == 7 and body["rest"] == 0
    assert {g["value"]: g["count"] for g in body["groups"]} == SEED.OPEN_BY_STAGE
    assert "Metorite copy of Salesforce, as of 20" in answer
    assert mirror_tools.DELETED_LINE in answer
    listed = _body(await _tool(mr, mr.org_a, mirror_tools.FIND_TOOL, source="salesforce"))
    assert [o["object"] for o in listed["objects"]] == ["Opportunity", "Contact", "Account"]


# ── MR4 ─────────────────────────────────────────────────────────────────────


async def test_mr4_each_refusal_is_the_one_not_found_text(mr, app_engine) -> None:
    """A missing row, a disconnected row, a refused grant, an unknown source
    and an unknown object each give ONE text."""
    from orchestrator import mirror_tools

    _assert_non_priv(app_engine)
    await _seed(mr, mr.org_a)
    count = {"source": "salesforce", "object": "Opportunity"}
    answers = [
        await _tool(mr, mr.org_b, mirror_tools.COUNT_TOOL, **count),          # no row in org B
        await _tool(mr, mr.org_b, mirror_tools.FIND_TOOL, source="salesforce"),
        await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, perms=["integrations:use:*"],
                    **count),                                                   # no manage
        await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, perms=["integrations:manage"],
                    **count),                                                   # no use grant
        await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, source="hubspot",
                    object="Opportunity"),                                      # unknown source
        await _tool(mr, mr.org_a, mirror_tools.READ_TOOL, source="salesforce",
                    object="NoSuch__c"),                                        # unknown object
        await _tool(mr, mr.org_a, mirror_tools.READ_TOOL, source="salesforce",
                    object="../Opportunity"),                                   # another shape
    ]
    await _set_status(mr, mr.org_a, "disconnected")
    answers.append(await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, **count))
    assert set(answers) == {mirror_tools.NOT_FOUND_TEXT}


async def test_mr4_a_disconnect_between_two_calls_is_not_found(mr, app_engine) -> None:
    """Each call reads the row again: a disconnect between two calls of one
    run makes the second call "not found"."""
    from acb_common.db import tenant_session
    from gateway.connections import store
    from orchestrator import mirror_tools

    _assert_non_priv(app_engine)
    await _seed(mr, mr.org_a)
    args = {"source": "salesforce", "object": "Opportunity"}
    first = await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, **args)
    assert _body(first)["count"] == 12
    async with tenant_engine_scope(_dsn(mr)), tenant_session(mr.org_a) as db:
        row = await store.get(db, mr.org_a, "api:salesforce", "integrations")
        await store.disconnect(db, mr.org_a, row.id)
    second = await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, **args)
    assert second == mirror_tools.NOT_FOUND_TEXT


async def test_mr4_a_row_to_reconnect_gives_the_reconnect_text(mr, app_engine) -> None:
    from orchestrator import mirror_tools

    _assert_non_priv(app_engine)
    await _seed(mr, mr.org_a)
    await _set_status(mr, mr.org_a, "needs_reconnect")
    answer = await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, source="salesforce",
                         object="Opportunity")
    assert answer == mirror_tools.next_step_text("needs_reconnect")


# ── MR5 ─────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("case", ["other_host", "other_org_same_host", "copy_with_no_org_id",
                                  "copy_with_no_org_id_other_host",
                                  "credential_with_no_org_id", "credential_unreadable"])
async def test_mr5_another_source_gives_the_reconnect_text_and_no_record(
        mr, app_engine, case) -> None:
    """The sealed host AND the sealed Salesforce org id must equal the
    ``source_host`` and ``source_org_id`` of the run and of each object. A
    sandbox refresh keeps the host and changes the org id. Round 2, F2: a
    credential with no org id, and one that does not open, each give their
    own text, which deletes nothing. A member with no grant still gets the
    one not-found text."""
    from gateway.crm_sync import salesforce_mirror_read as reader
    from orchestrator import mirror_tools

    _assert_non_priv(app_engine)
    await _seed(mr, mr.org_a)
    if case == "other_host":
        await _reseal(mr, mr.org_a, api_domain="https://other.my.salesforce.com")
    elif case == "other_org_same_host":
        await _reseal(mr, mr.org_a, source_org_id="00D5g00000OTHER")
    elif case.startswith("copy_with_no_org_id"):
        _q(mr, "UPDATE crm_sync_cursors SET cursor_state = cursor_state - 'source_org_id' "
               "WHERE organization_id = CAST(:o AS uuid) AND module = "
               "'salesforce:obj:Contact'", o=mr.org_a)
        if case.endswith("other_host"):
            await _reseal(mr, mr.org_a, api_domain="https://other.my.salesforce.com")
    elif case == "credential_with_no_org_id":
        await _reseal(mr, mr.org_a, source_org_id="")
    else:
        _q(mr, "UPDATE integration_connections SET credentials_encrypted = 'not-a-blob' "
               "WHERE organization_id = CAST(:o AS uuid) AND provider = 'api:salesforce'",
           o=mr.org_a)
    code = {"credential_with_no_org_id": reader.ORG_ID_UNKNOWN,
            "credential_unreadable": reader.CREDENTIAL_UNREADABLE,
            "copy_with_no_org_id": reader.COPY_ORG_UNKNOWN}.get(case, reader.SOURCE_CHANGED)
    expected = mirror_tools.refusal_text(code)
    if code == reader.SOURCE_CHANGED:
        assert "Delete the copy, then sync again" in expected
    elif code == reader.COPY_ORG_UNKNOWN:
        assert "A sync is not enough" in expected and "deletes the copy" in expected
    else:
        assert "Do not delete the copy" in expected
    assert await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, perms=["integrations:use:*"],
                       source="salesforce", object="Account") == mirror_tools.NOT_FOUND_TEXT
    for name, args in ((mirror_tools.FIND_TOOL, {}),
                       (mirror_tools.READ_TOOL, {"object": "Account"}),
                       (mirror_tools.COUNT_TOOL, {"object": "Account"})):
        answer = await _tool(mr, mr.org_a, name, source="salesforce", **args)
        assert answer == expected, (case, name, answer[:200])
        assert "Kite Retail" not in answer and "salesforce.com" not in answer


# ── MR6 ─────────────────────────────────────────────────────────────────────


async def test_mr6_a_zoho_row_under_the_module_name_never_shows(mr, app_engine) -> None:
    """A Zoho row and a Zoho field under ``SF_Opportunity`` stay out of each
    read, count and find."""
    from orchestrator import mirror_tools

    _assert_non_priv(app_engine)
    await _seed(mr, mr.org_a)
    _q(mr, "INSERT INTO crm_module_records (organization_id, module, ext_source, ext_id, name, "
           "fields, ext_modified_at) VALUES (CAST(:o AS uuid), 'SF_Opportunity', 'zoho', "
           "'z-1', 'ZohoSentinelDeal', '{\"StageName\": \"Prospecting\", \"IsClosed\": false}', "
           "now() + interval '1 day')", o=mr.org_a)
    _q(mr, "INSERT INTO crm_field_defs (organization_id, entity, key, label, type, source) "
           "VALUES (CAST(:o AS uuid), 'module:SF_Opportunity', 'ZohoSentinelField', 'Zoho', "
           "'string', 'zoho')", o=mr.org_a)
    count = _body(await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, source="salesforce",
                              object="Opportunity", group_by="StageName"))
    assert count["count"] == 12
    assert {g["value"]: g["count"] for g in count["groups"]}["Prospecting"] == 3
    page = await _tool(mr, mr.org_a, mirror_tools.READ_TOOL, source="salesforce",
                       object="Opportunity", limit=50)
    assert "ZohoSentinel" not in page and len(_body(page)["records"]) == 12
    found = await _tool(mr, mr.org_a, mirror_tools.FIND_TOOL, source="salesforce",
                        words="zohosentinelfield opportunity")
    assert "ZohoSentinel" not in found
    bad = await _tool(mr, mr.org_a, mirror_tools.READ_TOOL, source="salesforce",
                      object="Opportunity", fields=["ZohoSentinelField"])
    assert bad == mirror_tools.BAD_ARGUMENT_TEXT


# ── MR7 ─────────────────────────────────────────────────────────────────────


async def test_mr7_filters_bind_their_keys_and_values(mr, app_engine) -> None:
    from orchestrator import mirror_tools

    _assert_non_priv(app_engine)
    await _seed(mr, mr.org_a)

    async def _count(filters: Any) -> Any:
        return await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, source="salesforce",
                           object="Opportunity", filters=filters)

    injected = _body(await _count([{"field": "Name", "op": "eq", "value": "x' OR 1=1 --"}]))
    assert injected["count"] == 0
    assert _body(await _count([{"field": "Name", "op": "contains", "value": "FIT-OUT"}]))[
        "count"] == 12
    # Amount is 150000 + 25000 * i: i >= 6 is 6 records, and a number compares as a number.
    assert _body(await _count([{"field": "Amount", "op": "gte", "value": "300000"}]))[
        "count"] == 6
    assert _body(await _count([{"field": "CloseDate", "op": "lte", "value": "2026-12-03"}]))[
        "count"] == 3
    term = {"field": "Name", "op": "contains", "value": "a"}
    for bad in ([{"field": "NoSuchKey", "op": "eq", "value": "x"}],
                [term] * 6,
                [{"field": "Name", "op": "eq", "value": "x" * 201}],
                [{"field": "Name", "op": "like", "value": "x"}],
                [{"field": "Amount", "op": "gte", "value": "lots"}],
                [{"field": "Name", "op": "eq", "value": "x", "extra": 1}]):
        assert await _count(bad) == mirror_tools.BAD_ARGUMENT_TEXT, bad


# ── MR9 ─────────────────────────────────────────────────────────────────────


async def test_mr9_a_1_mib_value_never_reaches_the_model_whole(mr, app_engine) -> None:
    from orchestrator import mirror_tools

    _assert_non_priv(app_engine)
    await _seed(mr, mr.org_a)
    _q(mr, "UPDATE crm_module_records SET fields = jsonb_set(fields, '{Description}', "
           "to_jsonb(repeat('S', 1048576))) WHERE organization_id = CAST(:o AS uuid) "
           "AND module = 'SF_Account'", o=mr.org_a)
    asked = await _tool(mr, mr.org_a, mirror_tools.READ_TOOL, source="salesforce",
                        object="Account", fields=["Description"], limit=50)
    assert len(asked.encode("utf-8")) <= mirror_tools.MAX_ANSWER_BYTES
    assert "S" * 2001 not in asked and "[cut: 1048576 characters in all]" in asked
    body = _body(asked)
    assert 1 <= len(body["records"]) <= 5
    assert body["after"] is not None or len(body["records"]) == 5
    default = _body(await _tool(mr, mr.org_a, mirror_tools.READ_TOOL, source="salesforce",
                                object="Account"))
    assert all("Description" not in r for r in default["records"]), "a textarea is left out"
    assert {"Id", "Name", "Industry"} <= set(default["records"][0])


async def test_mr9_postgres_cuts_each_value_before_python(mr, app_engine) -> None:
    """Round 2, R1: the reader gives each value cut by Postgres, before any
    cut of the tool. Mutation: pass ``cut=10**8`` to ``_READ_SQL``."""
    from acb_auth import build_access
    from acb_common.db import bind_tenant, clear_tenant, release_tenant
    from gateway.crm_sync import salesforce_mirror_read as reader
    from gateway.routes.api_connections import ChatCaller

    _assert_non_priv(app_engine)
    await _seed(mr, mr.org_a)
    _q(mr, "UPDATE crm_module_records SET fields = jsonb_set(fields, '{Description}', "
           "to_jsonb(repeat('S', 1048576))), name = repeat('N', 5000) "
           "WHERE organization_id = CAST(:o AS uuid) AND module = 'SF_Account'", o=mr.org_a)
    caller = ChatCaller(organization_id=mr.org_a, email=ADMIN,
                        has_permission=build_access(ADMIN_PERMS).has)
    clear_tenant()
    token = bind_tenant(mr.org_a)
    try:
        async with tenant_engine_scope(_dsn(mr)):
            page = await reader.read_records(caller, "Account", fields=["Description"])
    finally:
        release_tenant(token)
    marker = "… [cut: 1048576 characters in all]"
    for record in page.records:
        assert record["Description"] == "S" * reader.CUT + marker
        assert record["Name"] == "N" * reader.CUT + "… [cut: 5000 characters in all]"


@pytest.mark.parametrize("fields", [1, 3, 20])
async def test_mr9_non_ascii_pages_are_never_empty_and_page_to_the_end(
        mr, app_engine, fields) -> None:
    """Round 2, F1: values of Hindi, Tamil, Japanese and emoji in 1, 3 or 20
    fields. No answer is empty, each fits 32 KiB, and ``after`` reads every
    record once."""
    from orchestrator import mirror_tools

    _assert_non_priv(app_engine)
    await _seed(mr, mr.org_a)
    chars = ["क", "த", "日", "\U0001F600"]
    keys = [f"Wide{k:02d}__c" for k in range(fields)]
    for k, key in enumerate(keys):
        _q(mr, "INSERT INTO crm_field_defs (organization_id, entity, key, label, type, source, "
               "position) VALUES (CAST(:o AS uuid), 'module:SF_Account', :k, :k, 'string', "
               "'salesforce', :pos)", o=mr.org_a, k=key, pos=100 + k)
        _q(mr, "UPDATE crm_module_records SET fields = jsonb_set(fields, ARRAY[:k], "
               "to_jsonb(repeat(:c, 3000))) WHERE organization_id = CAST(:o AS uuid) "
               "AND module = 'SF_Account'", o=mr.org_a, k=key, c=chars[k % len(chars)])
    seen: list[str] = []
    after = None
    for _ in range(10):
        answer = await _tool(mr, mr.org_a, mirror_tools.READ_TOOL, source="salesforce",
                             object="Account", fields=keys, limit=50, after=after)
        assert len(answer.encode("utf-8")) <= mirror_tools.MAX_ANSWER_BYTES
        body = _body(answer)
        assert body["records"], "never an empty page while records remain"
        seen += [r["Id"] for r in body["records"]]
        if not body["more"]:
            break
        after = body["after"]
    assert sorted(seen) == sorted(r["Id"] for r in SEED.records()["Account"])
    assert len(seen) == len(set(seen)) == 5


# ── MR10 ────────────────────────────────────────────────────────────────────


async def test_mr10_pages_over_equal_times_give_each_record_once(mr, app_engine) -> None:
    from orchestrator import mirror_tools

    _assert_non_priv(app_engine)
    await _seed(mr, mr.org_a)
    _q(mr, "UPDATE crm_module_records SET ext_modified_at = '2026-11-21T10:00:00Z' "
           "WHERE organization_id = CAST(:o AS uuid) AND module = 'SF_Contact'", o=mr.org_a)
    # Three records with no time, so a page ends on one: the "-infinity" keyset.
    for contact in SEED.records()["Contact"][:3]:
        _q(mr, "UPDATE crm_module_records SET ext_modified_at = NULL WHERE organization_id = "
               "CAST(:o AS uuid) AND module = 'SF_Contact' AND ext_id = :i",
           o=mr.org_a, i=contact["Id"])
    seen: list[str] = []
    after = None
    for _ in range(5):
        body = _body(await _tool(mr, mr.org_a, mirror_tools.READ_TOOL, source="salesforce",
                                 object="Contact", limit=2, after=after))
        seen += [r["Id"] for r in body["records"]]
        after = body["after"]
        if after is None:
            break
    assert sorted(seen) == sorted(r["Id"] for r in SEED.records()["Contact"])
    assert len(seen) == len(set(seen)) == 6
    assert await _tool(mr, mr.org_a, mirror_tools.READ_TOOL, source="salesforce",
                       object="Contact", after="not-a-cursor") == mirror_tools.BAD_ARGUMENT_TEXT


# ── MR11 ────────────────────────────────────────────────────────────────────


async def test_mr11_a_count_is_exact_with_the_largest_groups_and_the_rest(
        mr, app_engine, monkeypatch) -> None:
    from gateway.crm_sync import salesforce_mirror_read as reader
    from orchestrator import mirror_tools

    _assert_non_priv(app_engine)
    await _seed(mr, mr.org_a)
    args = {"source": "salesforce", "object": "Opportunity", "group_by": "StageName"}
    body = _body(await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, **args))
    assert body["count"] == 12 and body["rest"] == 0
    counts = [g["count"] for g in body["groups"]]
    assert counts == sorted(counts, reverse=True) and sum(counts) == 12
    monkeypatch.setattr(reader, "MAX_GROUPS", 2)
    body = _body(await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, **args))
    assert [g["count"] for g in body["groups"]] == [3, 3] and body["rest"] == 6
    assert body["count"] == 12
    assert await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, source="salesforce",
                       object="Opportunity", group_by="NoSuch") == mirror_tools.BAD_ARGUMENT_TEXT


async def test_mr11_a_timeout_gives_the_narrow_text(mr, app_engine, monkeypatch) -> None:
    """The statement timeout covers a wait for a lock. With the store locked,
    the count stops at the bound and gives the fixed text, never a number."""
    from gateway.crm_sync import salesforce_mirror_read as reader
    from orchestrator import mirror_tools

    _assert_non_priv(app_engine)
    await _seed(mr, mr.org_a)
    assert reader.TIMEOUT_SQL == "SET LOCAL statement_timeout = '5s'"
    monkeypatch.setattr(reader, "TIMEOUT_SQL", "SET LOCAL statement_timeout = '300ms'")
    with mr.admin_engine.connect() as c:
        c.execute(text("BEGIN"))
        c.execute(text("LOCK TABLE crm_module_records IN ACCESS EXCLUSIVE MODE"))
        try:
            answer = await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, source="salesforce",
                                 object="Opportunity")
        finally:
            c.execute(text("ROLLBACK"))
    assert answer == mirror_tools.TOO_SLOW_TEXT
    assert "Narrow the filter" in answer


# ── CAPS-4: the sum of one number field ─────────────────────────────────────


async def test_caps4_a_sum_is_exact_and_server_side(mr, app_engine, monkeypatch) -> None:
    """CAPS-4 (task 5431): ``sum_field`` adds one number field in Postgres,
    over all matching records and in each group. A value that is not a plain
    number is left out, and ``summed`` says how many values the sum added.

    Mutations: drop the shape test of ``_SUM_PART``, and the value
    ``1e999999`` overflows ``numeric``, so the call fails. Drop
    ``check_sum_field``, and a text field sums with no refusal."""
    from gateway.crm_sync import salesforce_mirror_read as reader
    from orchestrator import mirror_tools

    _assert_non_priv(app_engine)
    await _seed(mr, mr.org_a)
    # The seed: 12 Opportunity records, Amount 150,000 + 25,000 * i.
    whole = sum(150000 + 25000 * i for i in range(12))
    args = {"source": "salesforce", "object": "Opportunity", "sum_field": "Amount"}
    body = _body(await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, **args))
    assert (body["count"], body["sum_field"], body["summed"]) == (12, "Amount", 12)
    assert body["sum"] == str(whole)
    # No currency code field: the answer says that the amounts add as numbers.
    assert body["sum_note"] == mirror_tools.NO_CURRENCY_NOTE
    monkeypatch.setattr(reader, "MAX_GROUPS", 2)
    grouped = _body(await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL,
                                group_by="StageName", **args))
    shown = sum(int(g["sum"]) for g in grouped["groups"])
    assert len(grouped["groups"]) == 2 and grouped["rest"] == 6
    assert int(grouped["rest_sum"]) == whole - shown
    # A value that is not a plain number is left out of the sum.
    _q(mr, "UPDATE crm_module_records SET fields = jsonb_set(fields, '{Amount}', "
           "to_jsonb('1e999999'::text)) WHERE organization_id = CAST(:o AS uuid) "
           "AND ext_source = 'salesforce' AND fields ->> 'Amount' = '150000'", o=mr.org_a)
    body = _body(await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, **args))
    assert (body["count"], body["summed"], body["sum"]) == (12, 11, str(whole - 150000))
    # A text field, and a key that is no field, are refused with the fixed text.
    for bad in ("Name", "Amount') OR 1=1 --"):
        assert await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, source="salesforce",
                           object="Opportunity", sum_field=bad) == mirror_tools.BAD_ARGUMENT_TEXT
    # Org B gets its own sum, and never the sum of org A. Org B changes a
    # different value, so the two sums differ.
    await _seed(mr, mr.org_b)
    _q(mr, "UPDATE crm_module_records SET fields = jsonb_set(fields, '{Amount}', "
           "to_jsonb('7'::text)) WHERE organization_id = CAST(:o AS uuid) "
           "AND ext_source = 'salesforce' AND fields ->> 'Amount' = '150000'", o=mr.org_b)
    b = _body(await _tool(mr, mr.org_b, mirror_tools.COUNT_TOOL, **args))
    assert (b["count"], b["summed"], b["sum"]) == (12, 12, str(whole - 150000 + 7))
    assert b["sum"] != body["sum"]


async def test_caps4_a_sum_of_two_currencies_groups_by_currency(mr, app_engine) -> None:
    """CAPS-4 fix round 1: on an object with ``CurrencyIsoCode``, a plain sum
    of a currency field is refused, and a sum grouped by that field gives a
    sum for each currency. A percent field is never added.

    Mutation: let ``check_sum_field`` skip the currency check, and the plain
    sum adds INR and USD into one number. Let ``count_answer`` keep ``sum``
    for ``BY_CURRENCY`` (and the reader keep it), and the mixed total shows."""
    from orchestrator import mirror_tools

    _assert_non_priv(app_engine)
    await _seed(mr, mr.org_a)
    _q(mr, "INSERT INTO crm_field_defs (organization_id, entity, key, label, type, source) "
           "VALUES (CAST(:o AS uuid), 'module:SF_Opportunity', 'CurrencyIsoCode', "
           "'Currency', 'picklist', 'salesforce'), (CAST(:o AS uuid), "
           "'module:SF_Opportunity', 'Probability', 'Probability', 'percent', 'salesforce')",
       o=mr.org_a)
    # The first 4 records are in USD, the other 8 in INR.
    _q(mr, "UPDATE crm_module_records SET fields = jsonb_set(fields, '{CurrencyIsoCode}', "
           "to_jsonb(CASE WHEN (fields ->> 'Amount')::numeric < 250000 THEN 'USD' "
           "ELSE 'INR' END)) WHERE organization_id = CAST(:o AS uuid) "
           "AND module = 'SF_Opportunity'", o=mr.org_a)
    args = {"source": "salesforce", "object": "Opportunity", "sum_field": "Amount"}
    assert await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL,
                       **args) == mirror_tools.MIXED_CURRENCY_TEXT
    assert await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, group_by="StageName",
                       **args) == mirror_tools.MIXED_CURRENCY_TEXT
    body = _body(await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL,
                             group_by="CurrencyIsoCode", **args))
    sums = {g["value"]: (g["count"], g["sum"]) for g in body["groups"]}
    usd = sum(150000 + 25000 * i for i in range(4))
    inr = sum(150000 + 25000 * i for i in range(4, 12))
    assert sums == {"USD": (4, str(usd)), "INR": (8, str(inr))}
    assert body["sum_note"] == mirror_tools.BY_CURRENCY_NOTE
    # Fix round 2: no whole sum and no rest_sum, each of which adds INR and USD.
    assert "sum" not in body and "rest_sum" not in body
    assert str(usd + inr) not in await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL,
                                             group_by="CurrencyIsoCode", **args)
    assert await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, source="salesforce",
                       object="Opportunity",
                       sum_field="Probability") == mirror_tools.SUM_PERCENT_TEXT


# ── DATA-3c: the average of one number field ────────────────────────────────


def _mean_text(values: list[Any]) -> str:
    """The fixture mean, at the 6 places of the reader, as exact text."""
    from decimal import Context, Decimal

    exact = Context(prec=1000)
    mean = exact.divide(sum((Decimal(str(v)) for v in values), Decimal(0)),
                        Decimal(len(values))).quantize(Decimal("0.000001"), context=exact)
    return format(mean.normalize(exact), "f")


def _opportunities() -> list[dict[str, Any]]:
    return SEED.records()["Opportunity"]


class _Statements:
    """The text of each statement that an engine sends while it is open."""

    def __init__(self) -> None:
        self.seen: list[str] = []

    def __enter__(self) -> list[str]:
        from sqlalchemy import event
        from sqlalchemy.engine import Engine

        event.listen(Engine, "before_cursor_execute", self._add)
        return self.seen

    def __exit__(self, *exc: Any) -> None:
        from sqlalchemy import event
        from sqlalchemy.engine import Engine

        event.remove(Engine, "before_cursor_execute", self._add)

    def _add(self, _conn: Any, _cursor: Any, statement: str, *_rest: Any) -> None:
        self.seen.append(statement)


async def test_data3c_an_average_is_exact_and_server_side(mr, app_engine, monkeypatch) -> None:
    """DATA-3c (task 5417): ``average_field`` gives the mean of one number
    field, over all matching records and in each group. Postgres gives the
    sum and the count of the plain numbers. A value that is not a plain
    number is left out, and ``averaged`` says how many values the mean used.

    Mutations: drop the shape test of ``_SUM_PART``, and the value
    ``1e999999`` overflows ``numeric``. Let ``check_average_field`` take a
    text field, and ``Name`` gives no refusal."""
    from orchestrator import mirror_tools

    _assert_non_priv(app_engine)
    await _seed(mr, mr.org_a)
    rows = _opportunities()
    args = {"source": "salesforce", "object": "Opportunity", "average_field": "Amount"}
    body = _body(await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, **args))
    assert (body["count"], body["average_field"], body["averaged"]) == (12, "Amount", 12)
    assert body["average"] == _mean_text([r["Amount"] for r in rows])
    assert body["average_note"] == mirror_tools.NO_CURRENCY_AVERAGE_NOTE
    assert "sum" not in body and "summed" not in body
    # Each stage gives the fixture mean of that stage.
    grouped = _body(await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL,
                                group_by="StageName", **args))
    stages: dict[str, list[Any]] = {}
    for r in rows:
        stages.setdefault(r["StageName"], []).append(r["Amount"])
    assert {g["value"]: (g["count"], g["average"], g["averaged"]) for g in grouped["groups"]} == {
        stage: (len(v), _mean_text(v), len(v)) for stage, v in stages.items()}
    assert grouped["rest"] == 0 and "rest_average" not in grouped
    # A filter narrows the mean, as it narrows the count.
    closed = _body(await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, filters=[
        {"field": "StageName", "op": "eq", "value": "Closed Won"}], **args))
    assert closed["average"] == _mean_text(stages["Closed Won"])
    # A value that is not a plain number is left out of the mean.
    _q(mr, "UPDATE crm_module_records SET fields = jsonb_set(fields, '{Amount}', "
           "to_jsonb('1e999999'::text)) WHERE organization_id = CAST(:o AS uuid) "
           "AND ext_source = 'salesforce' AND fields ->> 'Amount' = '150000'", o=mr.org_a)
    body = _body(await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, **args))
    kept = [r["Amount"] for r in rows if r["Amount"] != 150000]
    assert (body["count"], body["averaged"], body["average"]) == (12, 11, _mean_text(kept))
    # A text field, a key that is no field, and two measures in one call are
    # refused with the fixed text.
    for bad in ("Name", "StageName", "Amount') OR 1=1 --"):
        assert await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, source="salesforce",
                           object="Opportunity",
                           average_field=bad) == mirror_tools.BAD_ARGUMENT_TEXT
    assert await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, sum_field="Amount",
                       **args) == mirror_tools.BAD_ARGUMENT_TEXT
    # The SQL text does not change: a hostile key never reaches it, and a
    # hostile filter value sends the same statements as a plain one.
    hostile = "Amount') OR 1=1 --"
    with _Statements() as seen:
        await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, source="salesforce",
                    object="Opportunity", average_field=hostile)
    assert seen and not any(hostile in s for s in seen)

    async def _statements(value: str) -> list[str]:
        with _Statements() as seen:
            await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, group_by="StageName", filters=[
                {"field": "StageName", "op": "eq", "value": value}], **args)
        return seen

    plain = await _statements("Proposal")
    assert any("avg" in s or "count((CASE WHEN jsonb_typeof" in s for s in plain)
    assert await _statements("x' OR 1=1 --") == plain


async def test_data3c_an_average_of_two_currencies_groups_by_currency(mr, app_engine) -> None:
    """DATA-3c: the currency rule of the sum holds for the average. On an
    object with ``CurrencyIsoCode``, a plain average of a currency field is
    refused, and an average grouped by that field gives a mean for each
    currency, with no whole mean. A percent field takes an average.

    Mutation: let ``check_average_field`` skip the currency check, and the
    plain average mixes INR and USD."""
    from orchestrator import mirror_tools

    _assert_non_priv(app_engine)
    await _seed(mr, mr.org_a)
    _q(mr, "INSERT INTO crm_field_defs (organization_id, entity, key, label, type, source) "
           "VALUES (CAST(:o AS uuid), 'module:SF_Opportunity', 'CurrencyIsoCode', "
           "'Currency', 'picklist', 'salesforce'), (CAST(:o AS uuid), "
           "'module:SF_Opportunity', 'Probability', 'Probability', 'percent', 'salesforce')",
       o=mr.org_a)
    # The first 4 records are in USD, the other 8 in INR. Probability is 10 * i.
    _q(mr, "UPDATE crm_module_records SET fields = fields || jsonb_build_object("
           "'CurrencyIsoCode', CASE WHEN (fields ->> 'Amount')::numeric < 250000 THEN 'USD' "
           "ELSE 'INR' END, 'Probability', "
           "(((fields ->> 'Amount')::int - 150000) / 2500)::text) "
           "WHERE organization_id = CAST(:o AS uuid) AND module = 'SF_Opportunity'",
       o=mr.org_a)
    args = {"source": "salesforce", "object": "Opportunity", "average_field": "Amount"}
    assert await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL,
                       **args) == mirror_tools.MIXED_CURRENCY_TEXT
    assert await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, group_by="StageName",
                       **args) == mirror_tools.MIXED_CURRENCY_TEXT
    answer = await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, group_by="CurrencyIsoCode",
                         **args)
    body = _body(answer)
    amounts = [150000 + 25000 * i for i in range(12)]
    means = {g["value"]: (g["count"], g["average"], g["averaged"]) for g in body["groups"]}
    assert means == {"USD": (4, _mean_text(amounts[:4]), 4),
                     "INR": (8, _mean_text(amounts[4:]), 8)}
    assert body["average_note"] == mirror_tools.BY_CURRENCY_AVERAGE_NOTE
    assert "average" not in body and body["averaged"] == 12
    assert _mean_text(amounts) not in answer
    # A percent field takes an average, though it takes no sum.
    rate = _body(await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, source="salesforce",
                             object="Opportunity", average_field="Probability"))
    assert (rate["average"], rate["averaged"]) == (_mean_text([10 * i for i in range(12)]), 12)
    assert "average_note" not in rate


async def test_data3c_no_grant_and_org_b_get_no_average(mr, app_engine) -> None:
    """DATA-3c: the average reads under the grant of the count (MIR-Q6). A
    member without ``integrations:manage`` and a caller of org B get the one
    not-found text and no figure. Org B never gets the mean of org A.

    Mutation: let ``count_records`` skip ``_open`` (and so ``_granted_row``)
    for an average."""
    from orchestrator import mirror_tools

    _assert_non_priv(app_engine)
    await _seed(mr, mr.org_a)
    args = {"source": "salesforce", "object": "Opportunity", "average_field": "Amount"}
    mean_a = _mean_text([r["Amount"] for r in _opportunities()])
    for answer in (
        await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, perms=["integrations:use:*"], **args),
        await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, perms=["integrations:use:*"],
                    group_by="StageName", **args),
        await _tool(mr, mr.org_b, mirror_tools.COUNT_TOOL, **args),
        await _tool(mr, mr.org_b, mirror_tools.COUNT_TOOL, group_by="StageName", **args),
    ):
        assert answer == mirror_tools.NOT_FOUND_TEXT
        assert mean_a not in answer
    # Org B with its own copy gets its own mean. Org B changes one value, so
    # the two means differ.
    await _seed(mr, mr.org_b)
    _q(mr, "UPDATE crm_module_records SET fields = jsonb_set(fields, '{Amount}', "
           "to_jsonb('7'::text)) WHERE organization_id = CAST(:o AS uuid) "
           "AND ext_source = 'salesforce' AND fields ->> 'Amount' = '150000'", o=mr.org_b)
    b = _body(await _tool(mr, mr.org_b, mirror_tools.COUNT_TOOL, **args))
    amounts_b = [7 if r["Amount"] == 150000 else r["Amount"] for r in _opportunities()]
    assert (b["count"], b["averaged"], b["average"]) == (12, 12, _mean_text(amounts_b))
    assert b["average"] != mean_a


# ── DATA-3e: one number rule for the mirror and the dataset store ───────────


#: DATA-3e (task 6340): the five values whose answer changed, as jsonb, with
#: True when the one rule reads them as a number. CAPS-4 ``SUM_SHAPE``
#: (38 digits and 20 decimals, leading zeros) read each one the other way.
_CHANGED = (
    ("to_jsonb('007'::text)", False),
    ("to_jsonb(CAST(:digits31 AS text))", False),
    ("to_jsonb(CAST(:places25 AS text))", True),
    ("'1e40'::jsonb", True),
    ("CAST(:places25 AS jsonb)", True),
)


async def test_data3e_the_mirror_reads_a_number_by_the_rule_of_the_dataset_store(
        mr, app_engine) -> None:
    """DATA-3e (task 6340): the sum and the average of the mirror read a
    value as a number by ``jsonb_casts.number_of(source=True)``, the cast of
    the dataset store. On Postgres, the mirror's sum and count equal the sum
    and the count of that cast, row by row, over the five changed values.

    Mutation: put the old ``SUM_SHAPE`` test into ``_SUM_PART``, and the
    string ``007`` and the 31-digit string count, while the 25-place values
    and ``1e40`` do not."""
    from decimal import Context, Decimal, localcontext

    from acb_common import jsonb_casts
    from orchestrator import mirror_tools

    _assert_non_priv(app_engine)
    await _seed(mr, mr.org_a)
    digits31, places25 = "1" * 31, "0." + "0" * 24 + "1"
    for i, (value, _number) in enumerate(_CHANGED):
        _q(mr, "UPDATE crm_module_records SET fields = jsonb_set(fields, '{Amount}', "
               f"{value}) WHERE organization_id = CAST(:o AS uuid) "
               "AND ext_source = 'salesforce' AND fields ->> 'Amount' = :old",
           o=mr.org_a, old=str(150000 + 25000 * i), digits31=digits31, places25=places25)
    cast = jsonb_casts.number_of("r.fields", "'Amount'", source=True)
    rows = _q(mr, f"SELECT {cast} AS v FROM crm_module_records r "
                  "WHERE r.organization_id = CAST(:o AS uuid) AND r.ext_source = 'salesforce' "
                  "AND r.module = 'SF_Opportunity'", o=mr.org_a)
    numbers = [Decimal(r.v) for r in rows if r.v is not None]
    kept = [150000 + 25000 * i for i in range(len(_CHANGED), 12)]
    with localcontext(Context(prec=1000)):
        want = sum((Decimal(v) for v in kept), Decimal(0)) + Decimal("1e40") + 2 * Decimal(places25)
        assert sum(numbers, Decimal(0)) == want
    assert len(numbers) == len(kept) + sum(n for _v, n in _CHANGED)
    args = {"source": "salesforce", "object": "Opportunity"}
    total = _body(await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, sum_field="Amount", **args))
    assert (total["count"], total["summed"]) == (12, len(numbers))
    assert total["sum"] == format(want, "f")
    mean = _body(await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, average_field="Amount",
                             **args))
    assert mean["averaged"] == len(numbers)
    with localcontext(Context(prec=1000)):
        assert mean["average"] == _mean_text(numbers)


# ── MR13 ────────────────────────────────────────────────────────────────────


async def test_mr13_org_b_sees_no_row_field_or_count_of_org_a(mr, app_engine) -> None:
    from orchestrator import mirror_tools

    _assert_non_priv(app_engine)
    await _seed(mr, mr.org_a)
    await _seed(mr, mr.org_b)
    # Org A holds one more object, and one more opportunity.
    _q(mr, "INSERT INTO crm_field_defs (organization_id, entity, key, label, type, source) "
           "VALUES (CAST(:o AS uuid), 'module:SF_OrgASecret__c', 'Name', 'OrgASentinelLabel', "
           "'string', 'salesforce')", o=mr.org_a)
    _q(mr, "INSERT INTO crm_module_records (organization_id, module, ext_source, ext_id, name, "
           "fields) VALUES (CAST(:o AS uuid), 'SF_OrgASecret__c', 'salesforce', 'a-1', "
           "'OrgASentinelRecord', '{}'), (CAST(:o AS uuid), 'SF_Opportunity', 'salesforce', "
           "'a-2', 'OrgASentinelDeal', '{\"IsClosed\": false}')", o=mr.org_a)
    a = _body(await _tool(mr, mr.org_a, mirror_tools.COUNT_TOOL, source="salesforce",
                          object="Opportunity"))
    b = _body(await _tool(mr, mr.org_b, mirror_tools.COUNT_TOOL, source="salesforce",
                          object="Opportunity"))
    assert (a["count"], b["count"]) == (13, 12)
    found = await _tool(mr, mr.org_b, mirror_tools.FIND_TOOL, source="salesforce",
                        words="orgasecret orgasentinellabel")
    assert "OrgASentinel" not in found and "OrgASecret" not in found
    listed = await _tool(mr, mr.org_b, mirror_tools.FIND_TOOL, source="salesforce")
    assert "OrgASecret" not in listed
    page = await _tool(mr, mr.org_b, mirror_tools.READ_TOOL, source="salesforce",
                       object="Opportunity", limit=50)
    assert "OrgASentinel" not in page
    assert await _tool(mr, mr.org_b, mirror_tools.READ_TOOL, source="salesforce",
                       object="OrgASecret__c") == mirror_tools.NOT_FOUND_TEXT


# ── MR14 (the log line, against the real store) ─────────────────────────────


async def test_mr14_the_log_line_holds_no_record_value(mr, app_engine) -> None:
    from orchestrator import mirror_tools

    _assert_non_priv(app_engine)
    await _seed(mr, mr.org_a)
    with structlog.testing.capture_logs() as logs:
        await _tool(mr, mr.org_a, mirror_tools.READ_TOOL, source="salesforce",
                    object="Account", filters=[{"field": "Name", "op": "contains",
                                                "value": "FilterSentinel"}])
        await _tool(mr, mr.org_a, mirror_tools.READ_TOOL, source="salesforce", object="Account")
    lines = [e for e in logs if e.get("event") == "mirror.read"]
    assert len(lines) == 2
    assert all(set(e) <= {"event", "log_level", "tool", "object", "count", "code"}
               for e in lines), lines
    seen = repr(logs)
    for value in ("Kite Retail", "FilterSentinel", "kiteandco", SEED.SF_ORG_ID):
        assert value not in seen, value


# ── MIR-4b ──────────────────────────────────────────────────────────────────


async def test_mir4b_a_matched_field_past_the_cap_reaches_the_model(mr, app_engine) -> None:
    """An object with 80 fields and a match at position 70 lists that field.
    The cap of 60 cuts the unmatched fields, never the matched one, and the
    rest keep the describe order. (Seed fields such as Id match "account".)"""
    from gateway.crm_sync import salesforce_mirror_read as reader
    from orchestrator import mirror_tools

    _assert_non_priv(app_engine)
    await _seed(mr, mr.org_a)
    for k in range(80):
        key = "Region__c" if k == 70 else f"Pad{k:02d}__c"
        _q(mr, "INSERT INTO crm_field_defs (organization_id, entity, key, label, type, source, "
               "position) VALUES (CAST(:o AS uuid), 'module:SF_Account', :k, :k, 'string', "
               "'salesforce', :pos)", o=mr.org_a, k=key, pos=1000 + k)
    body = _body(await _tool(mr, mr.org_a, mirror_tools.FIND_TOOL, source="salesforce",
                             words="account region"))
    account = next(o for o in body["objects"] if o["object"] == "Account")
    keys = [f["key"] for f in account["fields"]]
    assert len(keys) == reader.MAX_FIND_FIELDS
    assert "Region__c" in keys, "the matched field at position 70 is listed"
    pads = [i for i, k in enumerate(keys) if k.startswith("Pad")]
    assert keys.index("Region__c") < min(pads), "matched fields come before the rest"
    assert [keys[i] for i in pads] == sorted(keys[i] for i in pads), "the rest keep the order"
    assert "Pad69__c" not in keys, "the unmatched fields still stop at the cap"
