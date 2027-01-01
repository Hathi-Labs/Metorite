"""MT-1b — every application table is tenant-scoped, or exempt with a reason.

Spec: ``project-docs/specs/saas_multitenancy.md`` §1.3 / MT-1b · WS-29 · D15.

The point of a generated migration is that nobody hand-writes 143 policies and
omits ``FORCE`` on one of them. The point of *this* file is the other half: that
a table added next month is covered **without anyone remembering**, which is the
same by-construction discipline root ``AGENTS.md`` constraint 10 already applies
to authentication and ``test_db_engine_seam.py`` applies to connection pools.

Two layers, because they fail at different times:

* **Source-level (always runs).** Every table the numbered migrations create is
  either in the generator's ``EXEMPT`` map or will be scoped by the generated
  migration. Catches a new table the moment its migration lands, months before
  anyone deploys.
* **Database-level (skips without Postgres).** The live catalog actually carries
  the column, ``FORCE`` and a policy. Catches a migration that was written but
  never applied.

⚠️ **Both layers here match on the column NAME.** Neither asks what an existing
``organization_id`` references. Three CRM tables had one that pointed at the
customer company, not the tenant, until WS-53 CRM-T1 renamed it to
``company_id`` (2026-10-11). That is why
``gen_tenant_migration.HOMONYM_BLOCKED`` exists, and why the partition
assertions ("every table is in exactly one bucket") live in
``test_tenancy_boundary.py``, which matches the foreign key's target. This file
does not make that check, despite what the paragraph above sounds like.

⚠️ **The exemption map IS the security review.** Adding a name to
``gen_tenant_migration.EXEMPT`` takes a table out of tenant isolation. It is the
only legitimate way out — and therefore the only way an illegitimate one gets in.
Every entry carries a reason and a reviewer is expected to challenge it.
"""
from __future__ import annotations

import importlib.util
import os
import re
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[2]


def _generator():
    """Import ``scripts/gen_tenant_migration.py`` (not an installed package)."""
    path = _REPO / "scripts" / "gen_tenant_migration.py"
    spec = importlib.util.spec_from_file_location("gen_tenant_migration", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["gen_tenant_migration"] = mod
    spec.loader.exec_module(mod)
    return mod


# ==========================================================================
# Source-level — always runs, no database.
# ==========================================================================
def test_every_table_is_scoped_or_exempt_with_a_reason() -> None:
    gen = _generator()
    tables = gen.discover_tables()
    assert len(tables) > 100, (
        "table discovery collapsed — the regex or the migration glob broke, and "
        "a coverage test that discovers nothing passes vacuously"
    )
    for name, reason in gen.EXEMPT.items():
        assert reason.strip(), f"{name} is exempt with no reason given"


def test_exemptions_are_deliberate_and_few() -> None:
    """A growing exemption list is how tenant isolation quietly stops meaning
    anything. This is a tripwire, not a hard limit — raise it *in a PR that
    explains why*, never to make a build green.

    Raised 15 → 16 by WS-17 EM-G11f1c (migration 276). The org purge writes
    ``email_detached_purges`` in the transaction that deletes the tenant, so
    each row outlives its tenant and no session can bind it. The test below
    pins that entry and its reason.

    Raised 16 → 19 by WS-TOF TOF-2b (``tool_failure_log.md`` §5.2, D225). The
    failure store holds the counts of platform code faults in three platform
    tables with no organization id and no tenant text. Only SECURITY DEFINER
    functions reach them. ``test_the_failure_store_tables_are_placed`` pins
    each entry and its reason.

    Raised 19 → 20 by WS-TO SBX-2 (``agent_sandbox.md`` §12.2 decision 5,
    migration 503). The sandbox door looks a capability up by its token hash
    before it knows the tenant, as the edge does for ``agent_token``.
    ``test_the_sandbox_capability_table_is_exempt_with_its_reason`` pins the
    entry and its reason.

    Raised 20 → 22 by WS-LNK LNK-2 (``integrations_console.md`` §3.8.4,
    migration 582). A program on a customer's machine starts and polls a
    pairing before any tenant exists for it (``connector_pairing``), and the
    door finds a link credential by its hash before it knows the tenant
    (``connector_link_credential``), as for ``agent_token``.
    ``test_the_connector_pairing_tables_are_exempt_with_their_reasons`` pins
    both entries and their reasons.

    Lowered 22 → 21 by task 6061b (migration 776). ``org_group`` has the tenant
    policy and FORCE row level security now, so it left the list.
    ``test_the_org_group_table_is_tenant_scoped`` pins that.

    Raised 21 → 22 by SRV-2a (``metorite_forge.md`` §23.3, task 7469). The trade
    of a one-time code of a machine finds the code by its hash before it knows
    the tenant, as for ``agent_token``.
    ``test_the_enroll_code_table_is_exempt_with_its_reason`` pins it."""
    gen = _generator()
    assert len(gen.EXEMPT) <= 22, (
        f"{len(gen.EXEMPT)} exempt tables. Each one is a table with no tenant "
        "isolation. Justify the growth explicitly."
    )


def test_the_sandbox_capability_table_is_exempt_with_its_reason() -> None:
    """WS-TO SBX-2 (``agent_sandbox.md`` §12.2 decision 5). The door reads a
    capability before it knows the tenant, so the table is RLS-EXEMPT, with
    the reason of ``agent_token``. The row keeps ``organization_id`` with a
    foreign key to the tenant, the hash is the key, and no column holds the
    token. The migration revokes PUBLIC and the Supabase roles, because a
    table with no policy is open to any role with a grant."""
    gen = _generator()
    assert "sandbox_capabilities" in gen.discover_tables()
    assert gen.EXEMPT.get("sandbox_capabilities") == (
        "looked up by token hash before the tenant is known; returns "
        "organization_id so the door can bind it"
    )
    assert "sandbox_capabilities" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "sandbox_capabilities" not in policies
    [migration] = [
        p for p in (_REPO / "infra" / "postgres").glob("[0-9]*_*.sql")
        if "CREATE TABLE IF NOT EXISTS sandbox_capabilities"
        in p.read_text(encoding="utf-8")
    ]
    body = migration.read_text(encoding="utf-8")
    create = body.split("CREATE TABLE IF NOT EXISTS sandbox_capabilities", 1)[1]
    columns = create.split(");", 1)[0]
    assert re.search(r"organization_id\s+UUID\s+NOT NULL REFERENCES organization \(id\) "
                     r"ON DELETE CASCADE", columns)
    assert re.search(r"token_sha256\s+TEXT\s+PRIMARY KEY", columns)
    assert "CHECK (token_sha256 ~ '^[0-9a-f]{64}$')" in columns
    assert "CHECK (expires_at <= created_at + interval '15 minutes')" in columns
    assert "CHECK (phase <> 'smoke' OR cardinality(write_scopes) = 0)" in columns
    assert not re.search(r"\btoken\s+TEXT", columns), "the table never holds the token"
    assert "ROW LEVEL SECURITY" not in body
    assert "REVOKE ALL ON TABLE sandbox_capabilities FROM PUBLIC;" in body
    assert "ARRAY['anon', 'authenticated', 'service_role']" in body
    assert "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE sandbox_capabilities TO acb_app;" \
        in body


def test_the_connector_pairing_tables_are_exempt_with_their_reasons() -> None:
    """WS-LNK LNK-2 (``integrations_console.md`` §3.8.4, rule h). The start
    and the poll of a pairing come before any tenant, and the door reads a
    link credential before it knows the tenant. Each row keeps
    ``organization_id`` with a foreign key, and a connection id only in the
    composite key of its own org. No column holds a code or a credential.
    The migration revokes PUBLIC and the Supabase roles, because a table
    with no policy is open to any role with a grant."""
    gen = _generator()
    tables = gen.discover_tables()
    assert gen.EXEMPT.get("connector_pairing") == (
        "a pairing is started and polled before any tenant exists; it holds "
        "hashes and display fields until an admin's session adds the org"
    )
    assert gen.EXEMPT.get("connector_link_credential") == (
        "looked up by credential hash before the tenant is known; returns "
        "organization_id so the door can bind it"
    )
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    for table in ("connector_pairing", "connector_link_credential"):
        assert table in tables
        assert table not in gen.HOMONYM_BLOCKED
        assert table not in policies
    [migration] = [
        p for p in (_REPO / "infra" / "postgres").glob("[0-9]*_*.sql")
        if "CREATE TABLE IF NOT EXISTS connector_pairing" in p.read_text(encoding="utf-8")
    ]
    body = migration.read_text(encoding="utf-8")
    assert "ROW LEVEL SECURITY" not in body
    pairing = body.split("CREATE TABLE IF NOT EXISTS connector_pairing", 1)[1].split(");", 1)[0]
    credential = body.split(
        "CREATE TABLE IF NOT EXISTS connector_link_credential", 1)[1].split(");", 1)[0]
    # Rule h: no member, no address and no other tenant text before the approval.
    for column in ("email", "member", "user_code ", "device_code ", "credential "):
        assert column not in pairing, column
    assert "CHECK (kind <> 'pairing' OR ((approved_at IS NULL) = (organization_id IS NULL)))" \
        in pairing
    assert "CHECK (expires_at IS NULL OR expires_at <= created_at + interval '10 minutes')" \
        in pairing
    assert re.search(r"organization_id\s+UUID\s+NOT NULL REFERENCES organization \(id\) "
                     r"ON DELETE CASCADE", credential)
    assert "CHECK (credential_hash ~ '^[0-9a-f]{64}$')" in credential
    assert not re.search(r"\bcredential\s+TEXT", credential), "the table never holds the credential"
    for block in (pairing, credential):
        assert ("FOREIGN KEY (connection_id, organization_id)\n"
                "        REFERENCES integration_connections (id, organization_id) "
                "ON DELETE CASCADE") in block
    assert ("CREATE UNIQUE INDEX IF NOT EXISTS integration_connections_id_org_key\n"
            "    ON integration_connections (id, organization_id);") in body
    for table in ("connector_pairing", "connector_link_credential"):
        assert f"REVOKE ALL ON TABLE {table} FROM PUBLIC;" in body
        assert f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {table} TO acb_app;" in body
    assert "ARRAY['anon', 'authenticated', 'service_role']" in body


def test_the_enroll_code_table_is_exempt_with_its_reason() -> None:
    """SRV-2a (``metorite_forge.md`` §23.3, task 7469). A new server trades a
    code before any tenant is known. The row keeps ``organization_id`` with a
    foreign key, and no column holds the code. The migration revokes PUBLIC and
    the Supabase roles, because a table with no policy is open to any role
    with a grant."""
    gen = _generator()
    assert "agent_enroll_code" in gen.discover_tables()
    assert gen.EXEMPT.get("agent_enroll_code") == (
        "spent by code hash before the tenant is known; returns "
        "organization_id so the trade can bind it"
    )
    assert "agent_enroll_code" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "agent_enroll_code" not in policies
    [migration] = [
        p for p in (_REPO / "infra" / "postgres").glob("[0-9]*_*.sql")
        if "CREATE TABLE IF NOT EXISTS agent_enroll_code" in p.read_text(encoding="utf-8")
    ]
    body = migration.read_text(encoding="utf-8")
    columns = body.split(
        "CREATE TABLE IF NOT EXISTS agent_enroll_code", 1)[1].split(");", 1)[0]
    assert re.search(r"organization_id\s+UUID\s+NOT NULL REFERENCES organization \(id\) "
                     r"ON DELETE CASCADE", columns)
    assert "^[0-9a-f]{64}$" in columns
    assert not re.search(r"^\s*(?:code|token)\s+TEXT", columns, re.M)
    assert "ROW LEVEL SECURITY" not in body
    assert "REVOKE ALL ON TABLE agent_enroll_code FROM PUBLIC;" in body
    assert "ARRAY['anon', 'authenticated', 'service_role']" in body
    assert "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE agent_enroll_code TO acb_app;" in body


def test_the_detached_purge_table_is_exempt_with_its_reason() -> None:
    """WS-17 EM-G11f1c (``email_app_master_plan.md`` §12.3.13.9.2). The org
    purge deletes the tenant in the transaction that writes each row of
    ``email_detached_purges``. So the table is RLS-EXEMPT, with the reason
    that its tenant no longer exists, and it carries no ``organization_id``
    for the generated phases to scope. The migration revokes PUBLIC and the
    Supabase roles, because a table with no policy is open to any role with
    a grant."""
    gen = _generator()
    assert "email_detached_purges" in gen.discover_tables()
    reason = gen.EXEMPT.get("email_detached_purges", "")
    assert "tenant no longer exists" in reason
    assert "email_detached_purges" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "email_detached_purges" not in policies
    [migration] = [
        p for p in (_REPO / "infra" / "postgres").glob("[0-9]*_*.sql")
        if "CREATE TABLE IF NOT EXISTS email_detached_purges"
        in p.read_text(encoding="utf-8")
    ]
    body = migration.read_text(encoding="utf-8")
    create = body.split("CREATE TABLE IF NOT EXISTS email_detached_purges", 1)[1]
    assert "organization_id" not in create.split(");", 1)[0]
    assert "REVOKE ALL ON TABLE email_detached_purges FROM PUBLIC;" in body
    assert "ARRAY['anon', 'authenticated', 'service_role']" in body
    # Fix round 1 (security review): the app role has NO grant on the table.
    # Three SECURITY DEFINER functions are the only way in.
    assert "REVOKE ALL ON TABLE email_detached_purges FROM acb_app;" in body
    assert "ON TABLE email_detached_purges TO" not in body, "a role got the table"
    for fn in ("record_detached_purges(uuid)", "claim_detached_purge(double precision)"):
        assert f"REVOKE ALL ON FUNCTION public.{fn} FROM PUBLIC;" in body
        assert f"GRANT EXECUTE ON FUNCTION public.{fn} TO acb_app;" in body
    assert len(re.findall(
        r"SECURITY DEFINER\s+SET search_path = pg_catalog, pg_temp", body)) == 3


def test_the_failure_store_tables_are_placed() -> None:
    """WS-TOF TOF-2b, fence P8 (``tool_failure_log.md`` §5 and §9). The two
    tenant tables are scoped, and the committed policy phase carries them. The
    three platform tables are exempt, each with its reason, and carry no
    ``organization_id``. The migration revokes every table privilege from
    PUBLIC, the Supabase roles and ``acb_app``, and five SECURITY DEFINER
    functions with a fixed path are the only way in."""
    gen = _generator()
    tables = gen.discover_tables()
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    for table in ("failure_events", "failure_org_days"):
        assert table in tables
        assert table not in gen.EXEMPT
        assert table not in gen.HOMONYM_BLOCKED
        assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies
    counts = "counts of platform code faults, no organization id, no tenant text"
    assert gen.EXEMPT.get("failure_fingerprints") == counts
    assert gen.EXEMPT.get("failure_daily") == counts
    assert "internal org" in gen.EXEMPT.get("failure_config", "")
    assert "no customer data" in gen.EXEMPT.get("failure_config", "")
    [migration] = [
        p for p in (_REPO / "infra" / "postgres").glob("[0-9]*_*.sql")
        if "CREATE TABLE IF NOT EXISTS failure_events" in p.read_text(encoding="utf-8")
    ]
    body = migration.read_text(encoding="utf-8")
    for table in ("failure_fingerprints", "failure_daily", "failure_config"):
        assert table in tables
        assert table not in policies
        create = body.split(f"CREATE TABLE IF NOT EXISTS {table}", 1)[1].split(");", 1)[0]
        assert "organization_id" not in create, table
        assert f"REVOKE ALL ON TABLE {table} FROM PUBLIC;" in body
        assert f"REVOKE ALL ON TABLE {table} FROM acb_app;" in body
        assert f"ON TABLE {table} TO" not in body, f"a role got {table}"
    assert "ARRAY['anon', 'authenticated', 'service_role']" in body
    assert len(re.findall(
        r"SECURITY DEFINER\s+SET search_path = pg_catalog, pg_temp", body)) == 5
    for fn in ("failure_tally", "failure_org_band", "failure_due", "failure_set",
               "failure_prune_daily"):
        assert re.search(rf"REVOKE ALL ON FUNCTION public\.{fn}\(", body), fn
        assert re.search(rf"GRANT EXECUTE ON FUNCTION public\.{fn}\([^;]*TO acb_app;", body), fn


def test_the_pending_ask_table_is_tenant_scoped() -> None:
    """WS-51 S2 (``chat_run_continuity.md`` §4 S2). ``chat_pending_ask`` holds
    the questions a run asks a member. It must never be exempt, and the
    committed policy phase must carry it."""
    gen = _generator()
    assert "chat_pending_ask" in gen.discover_tables()
    assert "chat_pending_ask" not in gen.EXEMPT
    assert "chat_pending_ask" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE chat_pending_ask FORCE  ROW LEVEL SECURITY" in policies


def test_the_chat_member_row_table_is_tenant_scoped() -> None:
    """WS-CO CO-11 (``chat_organization.md`` §10 and §18).
    ``chat_session_member`` holds the pin of one member on one chat. It must
    never be exempt, and the committed policy phase must carry it (R5)."""
    gen = _generator()
    assert "chat_session_member" in gen.discover_tables()
    assert "chat_session_member" not in gen.EXEMPT
    assert "chat_session_member" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE chat_session_member FORCE  ROW LEVEL SECURITY" in policies


def test_the_chat_join_log_table_is_tenant_scoped() -> None:
    """WS-CO CO-4 (``chat_organization.md`` §10). ``chat_join_log`` holds the
    shadow outcome of the join match of one member's new chat. It must never
    be exempt, and the committed policy phase must carry it (R5)."""
    gen = _generator()
    assert "chat_join_log" in gen.discover_tables()
    assert "chat_join_log" not in gen.EXEMPT
    assert "chat_join_log" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE chat_join_log FORCE  ROW LEVEL SECURITY" in policies


def test_the_connection_semantic_models_table_is_tenant_scoped() -> None:
    """WS-SEM SEM-12 (``semantic_model.md`` §10.4). ``connection_semantic_models``
    holds the versions of the model of one connection of an org. It must never
    be exempt, and the committed phases must carry it (R5). Mutation: remove
    the table from ``generated/01``, and this fails."""
    gen = _generator()
    assert "connection_semantic_models" in gen.discover_tables()
    assert "connection_semantic_models" not in gen.EXEMPT
    assert "connection_semantic_models" not in gen.HOMONYM_BLOCKED
    generated = _REPO / "infra" / "postgres" / "generated"
    add = (generated / "01_add_columns.sql").read_text(encoding="utf-8")
    policies = (generated / "04_policies.sql").read_text(encoding="utf-8")
    assert "ALTER TABLE connection_semantic_models\n    ADD COLUMN IF NOT EXISTS" in add
    assert "ALTER TABLE connection_semantic_models FORCE  ROW LEVEL SECURITY" in policies


def test_the_studio_skill_runs_table_is_tenant_scoped() -> None:
    """WS-TOF TOF-3a F12a (``ai_studio_rows/F12.md``). ``studio_skill_runs``
    holds the runs of a saved skill of an org. It must never be exempt, and
    the committed phases must carry it (R5). Mutation: remove the table from
    ``generated/04``, and this fails."""
    gen = _generator()
    assert "studio_skill_runs" in gen.discover_tables()
    assert "studio_skill_runs" not in gen.EXEMPT
    assert "studio_skill_runs" not in gen.HOMONYM_BLOCKED
    generated = _REPO / "infra" / "postgres" / "generated"
    add = (generated / "01_add_columns.sql").read_text(encoding="utf-8")
    policies = (generated / "04_policies.sql").read_text(encoding="utf-8")
    assert "ALTER TABLE studio_skill_runs\n    ADD COLUMN IF NOT EXISTS" in add
    assert "ALTER TABLE studio_skill_runs FORCE  ROW LEVEL SECURITY" in policies


def test_the_tool_gaps_table_is_tenant_scoped() -> None:
    """SBX-1a (``agent_sandbox.md`` §7.4, task 3800). ``tool_gaps`` holds the
    need of a member of an org, so it must never be exempt, and the committed
    phases must carry it (R5). Mutation: remove the table from
    ``generated/04``, and this fails."""
    gen = _generator()
    assert "tool_gaps" in gen.discover_tables()
    assert "tool_gaps" not in gen.EXEMPT
    assert "tool_gaps" not in gen.HOMONYM_BLOCKED
    generated = _REPO / "infra" / "postgres" / "generated"
    add = (generated / "01_add_columns.sql").read_text(encoding="utf-8")
    policies = (generated / "04_policies.sql").read_text(encoding="utf-8")
    assert "ALTER TABLE tool_gaps\n    ADD COLUMN IF NOT EXISTS" in add
    assert "ALTER TABLE tool_gaps FORCE  ROW LEVEL SECURITY" in policies


def test_the_user_tool_runs_table_is_tenant_scoped() -> None:
    """SBX-4b1 (``agent_sandbox.md`` §7.3, §12.4 decision 10, task 3986).
    ``user_tool_runs`` holds the steps of a member of an org, so it must never
    be exempt, and the committed phases must carry it (R5). Mutation: remove
    the table from ``generated/04``, and this fails."""
    gen = _generator()
    assert "user_tool_runs" in gen.discover_tables()
    assert "user_tool_runs" not in gen.EXEMPT
    assert "user_tool_runs" not in gen.HOMONYM_BLOCKED
    generated = _REPO / "infra" / "postgres" / "generated"
    add = (generated / "01_add_columns.sql").read_text(encoding="utf-8")
    policies = (generated / "04_policies.sql").read_text(encoding="utf-8")
    assert "ALTER TABLE user_tool_runs\n    ADD COLUMN IF NOT EXISTS" in add
    assert "ALTER TABLE user_tool_runs FORCE  ROW LEVEL SECURITY" in policies


def test_the_crm_settings_table_is_tenant_scoped() -> None:
    """WS-53 CRM-T5 (``crm_platform.md`` §3.1, §16 Q3). ``crm_settings`` holds
    the CRM mode of an organization and who in it may open the CRM. It must
    never be exempt, and the committed policy phase must carry it."""
    gen = _generator()
    assert "crm_settings" in gen.discover_tables()
    assert "crm_settings" not in gen.EXEMPT
    assert "crm_settings" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE crm_settings FORCE  ROW LEVEL SECURITY" in policies


def test_the_integration_connections_table_is_tenant_scoped() -> None:
    """WS-53 CRM-Z2 (``crm_platform.md`` §5.3). ``integration_connections``
    holds the tokens of each connection of an organization. It must never be
    exempt, and the committed policy phase must carry it."""
    gen = _generator()
    assert "integration_connections" in gen.discover_tables()
    assert "integration_connections" not in gen.EXEMPT
    assert "integration_connections" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE integration_connections FORCE  ROW LEVEL SECURITY" in policies


def test_the_crm_sync_runs_table_is_tenant_scoped() -> None:
    """WS-53 CRM-Z4/Z5 (``crm_platform.md`` §5.3). ``crm_sync_runs`` is the
    run lock and the health record of the mirror sync. It must never be
    exempt, and the committed policy phase must carry it."""
    gen = _generator()
    assert "crm_sync_runs" in gen.discover_tables()
    assert "crm_sync_runs" not in gen.EXEMPT
    assert "crm_sync_runs" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE crm_sync_runs FORCE  ROW LEVEL SECURITY" in policies


@pytest.mark.parametrize(
    "table",
    ["crm_source_profiles", "crm_pipelines", "crm_pipeline_stages", "crm_views",
     "crm_module_records", "crm_field_rules", "crm_field_sections",
     "crm_convert_mappings", "crm_lead_pipeline_stages"],
)
def test_the_crm_q1_q2_tables_are_tenant_scoped(table: str) -> None:
    """WS-53 CRM-Q1/Q2 (``crm_platform.md`` §18). The source profile and the
    deal pipelines hold one organization's data. None may be exempt, and the
    committed policy phase must carry each. CRM-Q6a adds the generic record
    store (§18.7)."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


def test_the_task_refs_table_is_tenant_scoped() -> None:
    """WS-57 TR-1 (``task_references.md`` §5). ``pm_task_refs`` holds the URLs
    of one organization's tasks. It must never be exempt, and the committed
    policy phase must carry it (R5)."""
    gen = _generator()
    assert "pm_task_refs" in gen.discover_tables()
    assert "pm_task_refs" not in gen.EXEMPT
    assert "pm_task_refs" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE pm_task_refs FORCE  ROW LEVEL SECURITY" in policies


def test_the_release_events_table_is_tenant_scoped() -> None:
    """WS-MCP SW-72 (``agent_coordination.md`` row SW-72, migration 538).
    ``pm_release_events`` holds the releases of one organization, and the
    read joins it to that organization's task references. It must never be
    exempt, and the committed policy phase must carry it (R5)."""
    gen = _generator()
    assert "pm_release_events" in gen.discover_tables()
    assert "pm_release_events" not in gen.EXEMPT
    assert "pm_release_events" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE pm_release_events FORCE  ROW LEVEL SECURITY" in policies


def test_the_github_writeback_ledger_is_tenant_scoped() -> None:
    """WS-SF SF-8a (``software_factory.md`` §4.3.3, migration 557).
    ``pm_github_writeback`` holds the write-back steps of one organization's
    GitHub issues. It must never be exempt, and the committed policy phase
    must carry it (R5)."""
    gen = _generator()
    assert "pm_github_writeback" in gen.discover_tables()
    assert "pm_github_writeback" not in gen.EXEMPT
    assert "pm_github_writeback" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE pm_github_writeback FORCE  ROW LEVEL SECURITY" in policies


def test_the_dispatch_record_is_tenant_scoped() -> None:
    """WS-MCP SW-108b-1 (``agent_coordination.md`` §3.12.10, migration 559).
    ``pm_agent_dispatches`` holds the tasks that the orchestrators of one
    organization gave out. It must never be exempt, and the committed policy
    phase must carry it (R5)."""
    gen = _generator()
    assert "pm_agent_dispatches" in gen.discover_tables()
    assert "pm_agent_dispatches" not in gen.EXEMPT
    assert "pm_agent_dispatches" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE pm_agent_dispatches FORCE  ROW LEVEL SECURITY" in policies


def test_the_answer_stand_in_record_is_tenant_scoped() -> None:
    """WS-MCP SW-121a (task 5037, ``agent_coordination.md`` §5.13.8, "The
    stand-in record"). ``pm_answer_stand_ins`` says which admin may answer an
    agent question for a member of one organization. It must never be exempt,
    and the committed policy phase must carry it (R5). Mutation: remove the
    table from ``generated/04``, and this fails."""
    gen = _generator()
    assert "pm_answer_stand_ins" in gen.discover_tables()
    assert "pm_answer_stand_ins" not in gen.EXEMPT
    assert "pm_answer_stand_ins" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE pm_answer_stand_ins FORCE  ROW LEVEL SECURITY" in policies


def test_the_notice_table_is_tenant_scoped() -> None:
    """WS-MCP SW-64 (task 5462, ``agent_coordination.md`` §3.11.1, migration
    655). ``pm_agent_run_notices`` holds the steers to the running agents of
    one organization. It must never be exempt, and the committed policy phase
    must carry it (R5). Mutation: remove the table from ``generated/04``, and
    this fails."""
    gen = _generator()
    assert "pm_agent_run_notices" in gen.discover_tables()
    assert "pm_agent_run_notices" not in gen.EXEMPT
    assert "pm_agent_run_notices" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE pm_agent_run_notices FORCE  ROW LEVEL SECURITY" in policies


def test_the_start_order_table_is_tenant_scoped() -> None:
    """FORGE-3 (task 5956, ``metorite_forge.md`` §4.4, migration 705).
    ``pm_agent_run_starts`` holds the start orders of the agent runs of one
    organization. It must never be exempt, and the committed policy phase
    must carry it (R5). Mutation: remove the table from ``generated/04``, and
    this fails."""
    gen = _generator()
    assert "pm_agent_run_starts" in gen.discover_tables()
    assert "pm_agent_run_starts" not in gen.EXEMPT
    assert "pm_agent_run_starts" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE pm_agent_run_starts FORCE  ROW LEVEL SECURITY" in policies


def test_the_work_log_table_is_tenant_scoped() -> None:
    """SRV-5a (task 7391, ``metorite_forge.md`` §23.5 E, migration 926).
    ``pm_agent_run_log`` holds what the agents of one organization said. It must
    never be exempt, and the committed policy phase must carry it (R5).
    Mutation: remove the table from ``generated/04``, and this fails."""
    gen = _generator()
    assert "pm_agent_run_log" in gen.discover_tables()
    assert "pm_agent_run_log" not in gen.EXEMPT
    assert "pm_agent_run_log" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE pm_agent_run_log FORCE  ROW LEVEL SECURITY" in policies


def test_the_run_seen_table_is_tenant_scoped() -> None:
    """FORGE-W8 (task 6065, ``metorite_forge.md`` §11.6a, migration 763).
    ``pm_agent_run_seen`` holds the marks of the members of one organization
    who saw an ended agent run. It must never be exempt, and the committed
    policy phase must carry it (R5). Mutation: remove the table from
    ``generated/04``, and this fails."""
    gen = _generator()
    assert "pm_agent_run_seen" in gen.discover_tables()
    assert "pm_agent_run_seen" not in gen.EXEMPT
    assert "pm_agent_run_seen" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE pm_agent_run_seen FORCE  ROW LEVEL SECURITY" in policies


def test_the_dispatch_cap_ledger_is_tenant_scoped() -> None:
    """H-444 gap 1 (``project_management_app.md`` §6.4, migration 575).
    ``pm_agent_dispatch_runs`` holds the agent runs of the members of one
    organization. It must never be exempt, and the committed policy phase
    must carry it (R5)."""
    gen = _generator()
    assert "pm_agent_dispatch_runs" in gen.discover_tables()
    assert "pm_agent_dispatch_runs" not in gen.EXEMPT
    assert "pm_agent_dispatch_runs" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE pm_agent_dispatch_runs FORCE  ROW LEVEL SECURITY" in policies


def test_the_public_doors_table_is_tenant_scoped() -> None:
    """STU-O1 (task 1506, ``crm_conversational.md`` CRM-M10, migration 607).
    ``public_doors`` holds the public surfaces of one organization. A public
    request finds its org only through the SECURITY DEFINER lookup, so the
    table must never be exempt, and the committed policy phase must carry it
    (R5)."""
    gen = _generator()
    assert "public_doors" in gen.discover_tables()
    assert "public_doors" not in gen.EXEMPT
    assert "public_doors" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE public_doors FORCE  ROW LEVEL SECURITY" in policies


@pytest.mark.parametrize("table", ["crm_forms", "crm_form_submissions", "crm_form_versions"])
def test_the_crm_forms_tables_are_tenant_scoped(table: str) -> None:
    """CRM-FORMS S2 (task 4936, ``crm_conversational.md`` CRM-M10, migration
    612). A web form and its submissions hold the data of one organization,
    and a submission holds what an outside person typed. Neither may be
    exempt, and the committed policy phase must carry each (R5)."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


@pytest.mark.parametrize("table", ["team_channels", "team_channel_participants"])
def test_the_team_channel_tables_are_tenant_scoped(table: str) -> None:
    """CH-TEAM-1a (task 2442, ``whatsapp_assistant_channel.md`` §19.3,
    migration 647). A team channel and its participants hold the data of one
    organization, and a participant holds a phone or an address. Neither may
    be exempt, and the committed policy phase must carry each (R5)."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


@pytest.mark.parametrize("table", ["team_channel_messages", "team_channel_readers",
                                   "team_channel_imports", "team_channel_insights",
                                   "team_channel_insight_marks",
                                   "team_channel_forgotten_senders",
                                   "team_chat_wa_devices", "team_chat_wa_links",
                                   "team_channel_gaps", "team_channel_files",
                                   "team_channel_file_drops", "team_channel_tags",
                                   "team_channel_answers",
                                   "team_chat_member_matches"])
def test_the_team_chat_tables_are_tenant_scoped(table: str) -> None:
    """TC-2a (task 6036, ``team_chats.md`` §3). A message of a work group, the
    people who may read it and the file that it came from hold the data of
    one organization. So does what happened in the group (TC-5a, task 6077), and
    the hash of a person whose messages an admin removed (TC-L3, task 6163). So do the
    linked WhatsApp device of an org, its links and the holes (TC-WA-1, task 4485). None may be exempt, and the committed policy phase must
    carry each (R5). Mutation: remove one from ``generated/04``, and this
    fails."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


@pytest.mark.parametrize("table", ["crm_import_runs", "crm_import_rows"])
def test_the_crm_import_tables_are_tenant_scoped(table: str) -> None:
    """CRX 6a (task 2735, ``crm_complete.md`` §12). An import holds the rows of a
    customer file: names, emails and phones. Neither table may be exempt, and the
    committed policy phase must carry both (R5). Mutation: remove one from
    ``generated/04``, and this fails."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


@pytest.mark.parametrize("table", ["crm_tags", "crm_record_tags"])
def test_the_crm_tag_tables_are_tenant_scoped(table: str) -> None:
    """CRX 6e (task 6132, ``crm_complete.md`` §12). A tag names the records of one
    organization. Neither table may be exempt, and the committed policy phase
    must carry both (R5). Mutation: remove one from ``generated/04``, and this
    fails."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


@pytest.mark.parametrize("table", ["crm_quotes", "crm_quote_lines"])
def test_the_crm_quote_tables_are_tenant_scoped(table: str) -> None:
    """CRX 10g-1 (task 7089, ``crm_complete.md`` §16). A quote holds the prices and the
    buyer of one organization. Neither table may be exempt, and the committed policy
    phase must carry both (R5). Mutation: remove one from ``generated/04``, and this
    fails."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


@pytest.mark.parametrize("table", ["crm_lead_assign_rules"])
def test_the_crm_lead_assign_rules_are_tenant_scoped(table: str) -> None:
    """CRX 10b (task 6195, ``crm_complete.md`` §16). A rule names the members and
    the lead lists of one organization. It may not be exempt, and the committed
    policy phase must carry it (R5). Mutation: remove it from ``generated/04``,
    and this fails."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


@pytest.mark.parametrize("table", ["crm_deleted_records", "crm_merged_ids"])
def test_the_crm_recycle_bin_is_tenant_scoped(table: str) -> None:
    """CRX 6d (task 6114, ``crm_complete.md`` §12). The bin holds deleted records of a
    customer. It may not be exempt, and the committed policy phase must carry it (R5).
    Mutation: remove it from ``generated/04``, and this fails."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


@pytest.mark.parametrize("table", ["crm_targets"])
def test_the_crm_targets_are_tenant_scoped(table: str) -> None:
    """CRX 9c (task 6151, ``crm_complete.md`` §15). A target holds the plan of one
    company and the address of a member. It may not be exempt, and the committed
    policy phase must carry it (R5). Mutation: remove it from ``generated/04``,
    and this fails."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


@pytest.mark.parametrize("table", ["crm_value_groups", "crm_value_group_members"])
def test_the_crm_value_group_tables_are_tenant_scoped(table: str) -> None:
    """CRX 2b (task 6056, ``crm_complete.md`` §5). A value group and its values
    hold the lead sources of one organization. Neither may be exempt, and the
    committed policy phase must carry both (R5). Mutation: remove one from
    ``generated/04``, and this fails."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


def test_the_team_channel_policy_table_is_tenant_scoped() -> None:
    """FO-43b (task 5512, ``whatsapp_assistant_channel.md`` §19.3, migration
    649). A policy binds a channel of one organization to one of its groups,
    and it decides what the bot posts there. It may not be exempt, and the
    committed policy phase must carry it (R5)."""
    table = "team_channel_policies"
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


def test_the_team_channel_act_table_is_tenant_scoped() -> None:
    """FO-43c-2a (task 6099, ``whatsapp_assistant_channel.md`` §19.3 Q-D,
    migration 725). An act holds the write that a member asked for in a team
    channel of one organization, and its task text. It may not be exempt, and
    the committed policy phase must carry it (R5). Mutation: remove the table
    from ``generated/04``, and this fails."""
    table = "team_channel_acts"
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


def test_the_team_channel_post_table_is_tenant_scoped() -> None:
    """CH-TEAM-2b (task 6008, ``whatsapp_assistant_channel.md`` §19.3
    CH-TEAM-2 decision 6, migration 784). A post row names a channel, a run
    and a member of one organization. It may not be exempt, and the
    committed policy phase must carry it (R5). Mutation: remove the table
    from ``generated/04``, and this fails."""
    table = "team_channel_posts"
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


def test_the_workflow_channel_post_level_table_is_tenant_scoped() -> None:
    """CH-TEAM-2c (task 6009, ``whatsapp_assistant_channel.md`` §19.3
    CH-TEAM-2c, migration 785). A level row names a workflow, a step, a
    channel and a member of one organization. It may not be exempt, and the
    committed policy phase must carry it (R5). Mutation: remove the table
    from ``generated/04``, and this fails."""
    table = "workflow_channel_post_levels"
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


def test_the_workflow_http_hosts_table_is_tenant_scoped() -> None:
    """FO-62a (task 4476, ``workflows_app.md`` §16.6). A row names a host that
    the workflows of one organization may call. It may not be exempt, and the
    committed policy phase must carry it (R5). Mutation: remove the table from
    ``generated/04``, and this fails."""
    table = "workflow_http_hosts"
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


def test_the_crm_consents_table_is_tenant_scoped() -> None:
    """CRM-FORMS S4 (task 1439, ``crm_conversational.md`` S4 build notes,
    migration 622). A consent row holds what an outside person agreed to,
    and their address. It may never be exempt, and the committed policy
    phase must carry it (R5). Mutation: remove the table from
    ``generated/04``, and this fails."""
    gen = _generator()
    assert "crm_consents" in gen.discover_tables()
    assert "crm_consents" not in gen.EXEMPT
    assert "crm_consents" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE crm_consents FORCE  ROW LEVEL SECURITY" in policies


def test_the_api_org_templates_table_is_tenant_scoped() -> None:
    """API-8a S3b (``api_connections.md`` §2.14, OT1, migration 591).
    ``api_org_templates`` holds the API templates that one org approved. It
    must never be exempt, and the committed phases must carry it (R5).
    Mutation: remove the table from ``generated/04``, and this fails."""
    gen = _generator()
    assert "api_org_templates" in gen.discover_tables()
    assert "api_org_templates" not in gen.EXEMPT
    assert "api_org_templates" not in gen.HOMONYM_BLOCKED
    generated = _REPO / "infra" / "postgres" / "generated"
    add = (generated / "01_add_columns.sql").read_text(encoding="utf-8")
    policies = (generated / "04_policies.sql").read_text(encoding="utf-8")
    assert "ALTER TABLE api_org_templates\n    ADD COLUMN IF NOT EXISTS" in add
    assert "ALTER TABLE api_org_templates FORCE  ROW LEVEL SECURITY" in policies


@pytest.mark.parametrize("table", ["pm_agent_runs", "pm_agent_run_activities",
                                   "pm_agent_run_strands", "pm_project_sequences",
                                   "pm_sequence_reservations"])
def test_the_agent_run_tables_are_tenant_scoped(table: str) -> None:
    """WS-55 EA-12a (``external_agent_access.md`` §12.1, EA12-1). The runs of
    an outside agent and their activities hold one organization's work. Neither
    may be exempt, and the committed policy phase must carry each (R5). SW-10a
    (§12.6) adds the strands of a run: a nudge and a recovery record. SW-27a
    (task 861) adds the project sequences and their reservations."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


def test_a_child_run_is_a_row_of_the_tenant_scoped_runs_table() -> None:
    """WS-MCP SW-39 (``agent_coordination.md`` §3.11.9). A child run is a row
    of ``pm_agent_runs``, so the policy of that table holds it (R5). The
    migration adds no table, no policy and no exemption. A child takes the
    ``organization_id`` default of the bound tenant, as every run insert
    does, and its one writer never names the column."""
    gen = _generator()
    assert "pm_agent_runs" in gen.discover_tables()
    assert "pm_agent_runs" not in gen.EXEMPT
    found = [p for p in (_REPO / "infra" / "postgres").glob("[0-9]*_*.sql")
             if "ADD COLUMN IF NOT EXISTS parent_run_id" in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    body = "\n".join(line for line in found[0].read_text(encoding="utf-8").splitlines()
                     if not line.startswith("--"))
    for word in ("CREATE TABLE", "POLICY", "ROW LEVEL SECURITY", "organization_id ="):
        assert word not in body, word
    from gateway.routes.projects import agent_runs

    # Task 5005: the live arm of the insert reads the org of the bound
    # session (``OWN_CONNECTION_LIVE_SQL``). So the fence reads the column
    # list only, and the insert still never writes the column.
    columns = agent_runs._INSERT_CHILD_SQL.split(")", 1)[0]
    assert columns.startswith("INSERT INTO pm_agent_runs (task_id,"), columns
    assert "organization_id" not in columns
    assert agent_runs.OWN_CONNECTION_LIVE_SQL in agent_runs._INSERT_CHILD_SQL
    assert "bound_org" in agent_runs._CHILDREN_SQL


def test_the_my_day_card_state_table_is_tenant_scoped() -> None:
    """WS-58 MD-2a (``my_day_feed.md`` §13.1). ``my_day_card_state`` holds what
    one member of one organization did with each card. It must never be
    exempt, and the committed policy phase must carry it (R5)."""
    gen = _generator()
    assert "my_day_card_state" in gen.discover_tables()
    assert "my_day_card_state" not in gen.EXEMPT
    assert "my_day_card_state" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE my_day_card_state FORCE  ROW LEVEL SECURITY" in policies


def test_the_my_day_judgments_table_is_tenant_scoped() -> None:
    """WS-58 MD-6a-1 (``my_day_feed.md`` §13.2). ``my_day_judgments`` holds
    what ``decide`` judged about one member's cards. It must never be exempt,
    and the committed policy phase must carry it (R5)."""
    gen = _generator()
    assert "my_day_judgments" in gen.discover_tables()
    assert "my_day_judgments" not in gen.EXEMPT
    assert "my_day_judgments" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE my_day_judgments FORCE  ROW LEVEL SECURITY" in policies


@pytest.mark.parametrize("table", ["reach_outbox", "reach_signal_log", "reach_requests"])
def test_the_reach_tables_are_tenant_scoped(table: str) -> None:
    """WS-59 RE-1a (``proactive_reach.md`` §7). The outbox holds the text
    Reach sent a member, and the log holds which cards it looked at. RE-5
    (§11.2) adds the requests of "Tell me on WhatsApp", which hold tenant
    text too. None may be exempt, and the committed policy phase must carry
    each (R5)."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


def test_the_push_subscriptions_table_is_tenant_scoped() -> None:
    """WS-66 PN-1 (``calendar_events_reminders.md`` §10.2 item 1). One row is
    one device of one member: the push service endpoint and its two keys. It
    must never be exempt, and the committed policy phase must carry it (R5).
    ``tests/unit/test_push_subscriptions.py`` runs the policy on a real
    Postgres (R8)."""
    gen = _generator()
    assert "push_subscriptions" in gen.discover_tables()
    assert "push_subscriptions" not in gen.EXEMPT
    assert "push_subscriptions" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE push_subscriptions FORCE  ROW LEVEL SECURITY" in policies


def test_the_fill_rank_table_is_tenant_scoped() -> None:
    """WS-53 CRM-Q17a-1 (``crm_platform.md`` §18.9.3 item 3). ``crm_field_fill``
    holds how full each field of one organization's CRM is. It must never be
    exempt, and the committed policy phase must carry it (R5)."""
    gen = _generator()
    assert "crm_field_fill" in gen.discover_tables()
    assert "crm_field_fill" not in gen.EXEMPT
    assert "crm_field_fill" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE crm_field_fill FORCE  ROW LEVEL SECURITY" in policies


@pytest.mark.parametrize(
    "table",
    ["kb_spaces", "kb_space_grants", "kb_pages", "kb_page_versions", "kb_links",
     "kb_chunks", "kb_favorites", "kb_page_proposals", "kb_gaps",
     "kb_sources", "kb_source_nodes", "kb_entities",
     "kb_sync_cursors", "kb_sync_runs", "kb_node_access",
     "kb_documents", "kb_source_includes"],
)
def test_the_knowledge_tables_are_tenant_scoped(table: str) -> None:
    """WS-61 KB-1, KB-3, KB-2f, KB-5a, KB-9a, KC-1a, KC-3, KC-4a and KC-5a
    (``knowledge_base.md`` §6.1, §8.4, §12, §14 and §21.7,
    ``knowledge_curation.md`` §16). The spaces, grants, pages, versions,
    links, the chunks of the index, the favourites of a member, the proposed
    edits of the assistant, the questions that Knowledge could not answer, the
    connected file sources with their folder trees, the cursors and runs of
    their sync, the provider readers of each node, and the text and the
    included folders of the index hold what
    one organization wrote down. None may be exempt, and the committed policy phase must carry each
    (R5)."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


@pytest.mark.parametrize(
    "table",
    ["email_mailbox_grants", "email_thread_assignments", "email_send_log",
     "email_mailbox_member_prefs"],
)
def test_the_shared_mailbox_tables_are_tenant_scoped(table: str) -> None:
    """WS-65 SM-1 (``shared_mailbox.md`` §8.2 step 1). The grants of a shared
    mailbox, who answers each thread, the log of each send and the All inboxes
    choices of a member hold what one organization does with its mail. None
    may be exempt, and the committed policy phase must carry each (R5)."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


def test_the_focus_sessions_table_is_tenant_scoped() -> None:
    """WS-MDC CC-5a (``my_day_command_centre.md`` §9.3, D-MD-5). A focus
    session holds the minutes of one member of one organization. It may not
    be exempt, and the committed policy phase must carry it (R5). RLS covers
    the org, and the routes add the member."""
    gen = _generator()
    assert "focus_sessions" in gen.discover_tables()
    assert "focus_sessions" not in gen.EXEMPT
    assert "focus_sessions" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE focus_sessions FORCE  ROW LEVEL SECURITY" in policies


def test_the_signature_image_table_is_tenant_scoped() -> None:
    """WS-17 SG-1 (``email_app_master_plan.md`` §23.4). A hosted signature
    image is served to anybody with its token, so RLS is what keeps the token
    of one organization from opening under the id of another (D-EM-68). The
    table may not be exempt, and the committed policy phase must carry it."""
    gen = _generator()
    assert "email_signature_images" in gen.discover_tables()
    assert "email_signature_images" not in gen.EXEMPT
    assert "email_signature_images" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE email_signature_images FORCE  ROW LEVEL SECURITY" in policies


def test_the_signature_settings_table_is_tenant_scoped() -> None:
    """WS-17 SG-2 (``email_app_master_plan.md`` §23.4). The row says which
    signature each send of a mailbox carries, so a row of one organization
    must never reach another. The table may not be exempt, and the committed
    policy phase must carry it."""
    gen = _generator()
    assert "email_signature_settings" in gen.discover_tables()
    assert "email_signature_settings" not in gen.EXEMPT
    assert "email_signature_settings" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE email_signature_settings FORCE  ROW LEVEL SECURITY" in policies


def test_the_embedding_bits_table_is_tenant_scoped() -> None:
    """Task 6214 (``find_engine.md`` §3.2). Each row is a copy of the vector
    of one mail, so a row of one organization must never reach another. The
    table may not be exempt, and the committed policy phase must carry it."""
    gen = _generator()
    assert "email_embedding_bits" in gen.discover_tables()
    assert "email_embedding_bits" not in gen.EXEMPT
    assert "email_embedding_bits" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE email_embedding_bits FORCE  ROW LEVEL SECURITY" in policies


@pytest.mark.parametrize("table", ["reminders", "reminder_events"])
def test_the_reminder_tables_are_tenant_scoped(table: str) -> None:
    """WS-66 RM-1 (``calendar_events_reminders.md`` §5.2, D114). A reminder
    and its ledger hold the private nudges of one member of one
    organization. Neither may be exempt, and the committed policy phase must
    carry each (R5). RLS covers the org, and the routes add the member."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


@pytest.mark.parametrize("table", ["calendar_entries", "calendar_entry_attendees"])
def test_the_calendar_entry_tables_are_tenant_scoped(table: str) -> None:
    """WS-CAL CE-4 (``calendar_events_reminders.md`` §3.3, D138). An entry and
    its attendees hold the events of the members of one organization. Neither
    may be exempt, and the committed policy phase must carry each (R5). RLS
    covers the org, and the routes add the owner or the attendee row."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


def test_the_job_queue_table_is_tenant_scoped() -> None:
    """WS-BRIEF BR-1a (``docs/job_queue.md``). A job holds one unit of
    background work of one organization, and its payload can name tenant
    data. The table may not be exempt, and the committed policy phase must
    carry it (R5)."""
    gen = _generator()
    assert "jobs" in gen.discover_tables()
    assert "jobs" not in gen.EXEMPT
    assert "jobs" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE jobs FORCE  ROW LEVEL SECURITY" in policies


def test_the_chat_topic_table_is_tenant_scoped() -> None:
    """WS-CO CO-2a (``chat_organization.md`` §6 and §10). ``chat_topic`` holds
    the company topics of an org and the private topics of its members. It
    must never be exempt, and the committed policy phase must carry it (R5)."""
    gen = _generator()
    assert "chat_topic" in gen.discover_tables()
    assert "chat_topic" not in gen.EXEMPT
    assert "chat_topic" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE chat_topic FORCE  ROW LEVEL SECURITY" in policies


@pytest.mark.parametrize("table", ["unattended_runs", "unattended_incidents"])
def test_the_unattended_ledger_tables_are_tenant_scoped(table: str) -> None:
    """WS-BRIEF AUTO-2 (``docs/job_queue.md`` §9). A ledger row and an
    incident record the unattended work of one organization. The tables may
    not be exempt, and the committed policy phase must carry them (R5)."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


@pytest.mark.parametrize("table", ["brief_runs", "brief_claims"])
def test_the_brief_tables_are_tenant_scoped(table: str) -> None:
    """WS-BRIEF BR-4 (``core_brief.md`` §3.4). A brief run and its claims hold
    the lines of one member of one organization. The tables may not be
    exempt, and the committed policy phase must carry each (R5)."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


@pytest.mark.parametrize("table", ["studio_skills", "studio_skill_versions"])
def test_the_studio_skill_tables_are_tenant_scoped(table: str) -> None:
    """WS-STU F1 (``ai_studio.md`` §3.5). A skill and its versions hold the
    instructions that one organization wrote for its assistant. The tables
    may not be exempt, and the committed policy phase must carry each (R5)."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


@pytest.mark.parametrize("table", ["package_install", "package_contribution"])
def test_the_package_registry_tables_are_tenant_scoped(table: str) -> None:
    """WS-PKG PKG-4 (``package_host.md`` §5.1). An install and its claims
    hold the apps that one organization installed and who sees them. The
    tables may not be exempt, and the committed policy phase must carry each
    (R5)."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


def test_the_package_field_value_table_is_tenant_scoped() -> None:
    """WS-PKG PKG-13 (``package_host.md`` §5.1 and §8.3). An extension value
    holds the data that one organization wrote on its host records. The table
    may not be exempt, and the committed policy phase must carry it (R5)."""
    table = "package_field_value"
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


@pytest.mark.parametrize(
    "table", ["studio_objects", "studio_object_fields", "studio_records", "studio_record_hot",
              "studio_record_changes", "studio_batches", "studio_batch_items",
              "studio_saved_views", "studio_object_counters", "integration_attention",
              "studio_mcp_tool_approvals", "member_action",
              "studio_record_files", "studio_org_account_approvals",
              "studio_code_lists", "studio_codes", "studio_code_favourites",
              "studio_package_logos",
              "studio_app_assets", "studio_data_backups",
              "studio_backup_rows", "studio_backup_files",
              "studio_migration_rows", "studio_record_vectors"],
)
def test_the_studio_object_tables_are_tenant_scoped(table: str) -> None:
    """WS-STU C1 (``ai_studio.md`` §3.1). An object, its fields, its records,
    their hot rows and their change history (C4a-1) hold the data of one
    organization's apps. The asks of an admin for a connection (I8b-1a) are
    the asks of one organization's members. The tables
    may not be exempt, and the committed policy phase must carry each (R5)."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


def test_the_studio_org_gauge_is_tenant_scoped() -> None:
    """WS-STU C10a (``ai_studio.md`` §3.1). ``studio_org_usage`` holds the count
    of the records of one org and their bytes. It may not be exempt, and the
    committed policy phase must carry it (R5)."""
    gen = _generator()
    assert "studio_org_usage" in gen.discover_tables()
    assert "studio_org_usage" not in gen.EXEMPT
    assert "studio_org_usage" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE studio_org_usage FORCE  ROW LEVEL SECURITY" in policies


def test_the_seat_waiting_table_is_tenant_scoped() -> None:
    """WS-SGN SGN-7 (``signin_and_joining.md`` §4.5). A row names a member of
    one organization who waits for a seat. The table may not be exempt, and
    the committed policy phase must carry it (R5)."""
    gen = _generator()
    assert "seat_waiting" in gen.discover_tables()
    assert "seat_waiting" not in gen.EXEMPT
    assert "seat_waiting" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE seat_waiting FORCE  ROW LEVEL SECURITY" in policies


@pytest.mark.parametrize("table", ["usage_minute", "usage_day"])
def test_the_usage_tables_are_tenant_scoped(table: str) -> None:
    """USG-2 (``operator_usage_analytics.md`` §5). A row names a member of one
    organization and a module that they used. The table may not be exempt, and
    the committed policy phase must carry it (R5)."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


def test_the_goal_record_table_is_tenant_scoped() -> None:
    """WS-WEB WEB-10 (``web_research.md`` §6). A goal record holds the
    objective of one member of one organization. The table may not be
    exempt, and the committed policy phase must carry it (R5)."""
    gen = _generator()
    assert "goal_records" in gen.discover_tables()
    assert "goal_records" not in gen.EXEMPT
    assert "goal_records" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE goal_records FORCE  ROW LEVEL SECURITY" in policies


@pytest.mark.parametrize(
    "table", ["pm_cycles", "pm_cycle_tasks", "pm_cycle_committed", "pm_cycle_capacity"],
)
def test_the_cycle_tables_are_tenant_scoped(table: str) -> None:
    """WS-39 SP-1 (``project_management_app.md`` §13.2a). A cycle, its tasks
    and its two snapshots hold the plan of one organization. The tables may
    not be exempt, and the committed policy phase must carry each (R5)."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


def test_the_project_update_table_is_tenant_scoped() -> None:
    """WS-39 LP-1a (``project_management_app.md`` §14.2a). An update tells
    how one project of one organization goes. The table may not be exempt,
    and the committed policy phase must carry it (R5)."""
    gen = _generator()
    assert "pm_project_updates" in gen.discover_tables()
    assert "pm_project_updates" not in gen.EXEMPT
    assert "pm_project_updates" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE pm_project_updates FORCE  ROW LEVEL SECURITY" in policies


@pytest.mark.parametrize("table", ["pm_templates", "pm_template_applies"])
def test_the_template_tables_are_tenant_scoped(table: str) -> None:
    """WS-39 TPL-1a (``project_management_app.md`` §14.8). A template holds
    the statuses, the fields and the starter tasks of one organization, and
    an apply record holds a member's key. The tables may not be exempt, and
    the committed policy phase must carry each (R5)."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


def test_the_plan_apply_table_is_tenant_scoped() -> None:
    """WS-39 EM-2 (``project_management_app.md`` §13.10.5). A row names a
    member, the key of the call and each task that the call made or moved.
    The table may not be exempt, and the committed policy phase must carry it
    (R5)."""
    gen = _generator()
    assert "pm_plan_applies" in gen.discover_tables()
    assert "pm_plan_applies" not in gen.EXEMPT
    assert "pm_plan_applies" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE pm_plan_applies FORCE  ROW LEVEL SECURITY" in policies


def test_the_project_change_log_is_tenant_scoped() -> None:
    """LOG-3 (``project_management_app.md`` §3.8a.3). The log holds the text of
    deleted projects of one organization. The table may not be exempt, and the
    committed policy phase must carry it (R5). The second policy, which hides
    private rows, is in the numbered file and ``test_pm_change_log_r8.py``."""
    gen = _generator()
    assert "pm_change_log" in gen.discover_tables()
    assert "pm_change_log" not in gen.EXEMPT
    assert "pm_change_log" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE pm_change_log FORCE  ROW LEVEL SECURITY" in policies


def test_the_epic_contract_table_is_tenant_scoped() -> None:
    """SP-8a (``project_management_app.md`` §13.3). The contract of an epic
    holds the outcome and the checks of one org's work. The table may not be
    exempt, and the committed policy phase must carry it (R5). The numbered
    file's own policy is pinned in ``test_epic_contract_r8.py``."""
    gen = _generator()
    assert "pm_epic_contracts" in gen.discover_tables()
    assert "pm_epic_contracts" not in gen.EXEMPT
    assert "pm_epic_contracts" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE pm_epic_contracts FORCE  ROW LEVEL SECURITY" in policies


def test_the_box_health_table_is_tenant_scoped() -> None:
    """WS-MCP SW-77a (``agent_coordination.md`` SW-77a). The machine record
    holds the health of one org's boxes. The table may not be exempt, and the
    committed policy phase must carry it (R5). The numbered file's own policy
    is pinned in ``test_agent_box_health_r8.py``."""
    gen = _generator()
    assert "agent_box_health" in gen.discover_tables()
    assert "agent_box_health" not in gen.EXEMPT
    assert "agent_box_health" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE agent_box_health FORCE  ROW LEVEL SECURITY" in policies


def test_the_machine_marks_table_is_tenant_scoped() -> None:
    """MCAP-6a (``agent_coordination.md`` §3.12.19). A row names a member and
    a machine of one org. The table may not be exempt, and the committed policy
    phase must carry it (R5). Mutation: take it out of ``generated/04``."""
    gen = _generator()
    assert "agent_machine_marks" in gen.discover_tables()
    assert "agent_machine_marks" not in gen.EXEMPT
    assert "agent_machine_marks" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE agent_machine_marks FORCE  ROW LEVEL SECURITY" in policies


def test_the_machine_outages_table_is_tenant_scoped() -> None:
    """MCAP-6c (``agent_coordination.md`` §3.12.19). A row names a member and
    a machine of one org. The table may not be exempt, and the committed policy
    phase must carry it (R5). Mutation: take it out of ``generated/04``."""
    gen = _generator()
    assert "agent_machine_outages" in gen.discover_tables()
    assert "agent_machine_outages" not in gen.EXEMPT
    assert "agent_machine_outages" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE agent_machine_outages FORCE  ROW LEVEL SECURITY" in policies


def test_the_cloud_places_table_is_tenant_scoped() -> None:
    """CLD-3a (``metorite_forge.md`` §19.5). A row names a member of one org.
    The table may not be exempt, and the committed policy phase must carry it
    (R5). Mutation: take the table out of ``generated/04``, and this fails."""
    gen = _generator()
    assert "agent_cloud_places" in gen.discover_tables()
    assert "agent_cloud_places" not in gen.EXEMPT
    assert "agent_cloud_places" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE agent_cloud_places FORCE  ROW LEVEL SECURITY" in policies


def test_generated_policies_carry_all_four_load_bearing_clauses() -> None:
    """FORCE, WITH CHECK and the missing-ok flag each have an incident behind
    them (saas_multitenancy_implementation.md §1.1). Drop any one and the
    migration still applies cleanly while isolation is silently wrong."""
    gen = _generator()
    sql = gen.gen_policies(["some_table"])
    assert "ENABLE ROW LEVEL SECURITY" in sql
    assert "FORCE  ROW LEVEL SECURITY" in sql, (
        "ENABLE alone leaves the table OWNER reading every tenant"
    )
    assert "USING      (organization_id" in sql
    assert "WITH CHECK (organization_id" in sql, (
        "without WITH CHECK a tenant can WRITE a row stamped with another "
        "tenant's id — USING only filters reads"
    )
    assert "current_setting('app.tenant_id', true)" in sql, (
        "the missing-ok flag must be true, or an unset GUC RAISES instead of "
        "returning NULL and every unconverted path 500s at once"
    )


def test_the_generated_set_on_disk_matches_the_tables_that_exist() -> None:
    """The committed phase files must name exactly the tables the ladder
    creates — no missing table, and **no name that is not a table at all**.

    Both halves have a measured incident behind them (2026-08-10):

    - `pm_intake` and `pm_task_watchers` (migrations 164/165) were absent from
      all four committed phase files. Promoting the set would have given them a
      tenant column and **no policy** — two Projects tables silently readable
      and writable across tenants while everything around them failed closed.
    - `04_policies.sql` carried ``ALTER TABLE if ENABLE ROW LEVEL SECURITY``.
      There is no table named ``if``: the generator regexed `CREATE TABLE`
      out of *comment prose* (a backticked ``CREATE TABLE IF NOT EXISTS`` in
      `143_access_request.sql`). That statement cannot run, and phase 4 is
      applied **by hand against production in a maintenance window**, so it
      would have aborted the promotion part-way through.

    This is the only test that reads the committed artifact rather than calling
    the generator, which is exactly why it catches a stale checkout.
    """
    generated = _REPO / "infra" / "postgres" / "generated" / "04_policies.sql"
    if not generated.is_file():
        pytest.skip("generated set not present in this checkout")

    gen = _generator()
    expected = set(gen.discover_tables()) - set(gen.EXEMPT) - set(gen.HOMONYM_BLOCKED)
    on_disk = set(
        re.findall(r"ALTER TABLE ([a-z_][a-z0-9_]*) ENABLE ROW LEVEL SECURITY",
                   generated.read_text(encoding="utf-8"))
    )

    phantom = sorted(on_disk - expected)
    assert not phantom, (
        f"{phantom} appear in the promotion script but are not tables the "
        "migrations create. Do not delete the lines — fix the generator and "
        "regenerate: `uv run python scripts/gen_tenant_migration.py`."
    )
    missing = sorted(expected - on_disk)
    assert not missing, (
        f"{missing} carry no RLS policy in the committed set — they would be "
        "cross-tenant readable after promotion. Regenerate: "
        "`uv run python scripts/gen_tenant_migration.py`."
    )


def test_add_column_phase_is_nullable_and_defaulted() -> None:
    """Phase 1 must not scan or lock — that is what makes it safe on a live box.
    And the DEFAULT is what means no INSERT statement in 209 gateway files
    changes (§1.3)."""
    gen = _generator()
    sql = gen.gen_add_columns(["some_table"])
    assert "ADD COLUMN IF NOT EXISTS organization_id UUID" in sql
    assert "DEFAULT current_setting('app.tenant_id', true)::uuid" in sql
    assert "NOT NULL" not in sql, (
        "phase 1 must stay nullable — NOT NULL here takes ACCESS EXCLUSIVE and "
        "scans the table, which is the phase-3 problem, not the phase-1 one"
    )


def test_constraint_phase_refuses_to_run_before_the_backfill() -> None:
    gen = _generator()
    sql = gen.gen_constraints(["some_table"])
    assert "RAISE EXCEPTION" in sql and "unowned rows" in sql


def test_generated_files_are_outside_the_replayed_sequence() -> None:
    """`apply_migrations.sh` replays `infra/postgres/[0-9]*.sql` on every deploy.

    MT-1b must NOT land there: phase 3 is ACCESS EXCLUSIVE across 135 tables and
    phase 4 is a cliff that dark-fails every unbound connection. Promoting it is
    a human act in a window — not a consequence of a file reaching main.
    """
    generated = _REPO / "infra" / "postgres" / "generated"
    if not generated.is_dir():
        pytest.skip("generator has not been run in this tree")
    for path in generated.glob("*.sql"):
        assert not path.name[0].isdigit() or path.parent.name == "generated"
    replayed = {p.name for p in (_REPO / "infra" / "postgres").glob("[0-9]*_*.sql")}
    assert not (replayed & {p.name for p in generated.glob("*.sql")})


# ==========================================================================
# Database-level — skips without Postgres. NEVER report a skip as a pass.
# ==========================================================================
def _db_ready() -> bool:
    # The launch-time snapshot (tests/conftest.py), not the live variable:
    # litellm's import-time load_dotenv() can plant a dev .env's DATABASE_URL
    # into os.environ mid-collection, which would point these tests at an
    # unmigrated local database instead of skipping. Fall back to the live
    # variable only when the snapshot was never taken (running outside pytest).
    snap = os.environ.get("_ACB_DATABASE_URL_AT_LAUNCH")
    if snap is not None:
        return bool(snap)
    return bool(os.environ.get("DATABASE_URL"))


_needs_db = pytest.mark.skipif(
    not _db_ready(),
    reason="needs a migrated Postgres (DATABASE_URL unset). ⚠️ This test is the "
           "only one that proves the migration was actually APPLIED — a green "
           "run without it proves the SQL was written, not that it works.",
)


#: One row for each table of ``public``. ``test_tenancy_ladder_parity_r8.py`` runs
#: it on the promoted scratch schema in CI (task 609). AROH-1i (task 5058): only
#: a PRODUCT policy counts. The harness-only owner-parity policy of a Cloud SQL
#: scratch database must never make a table with no product policy pass.
LIVE_CATALOG_SQL = """
    SELECT c.relname                AS table_name,
           c.relrowsecurity         AS rls_enabled,
           c.relforcerowsecurity    AS rls_forced,
           EXISTS (SELECT 1 FROM information_schema.columns col
                    WHERE col.table_name = c.relname
                      AND col.column_name = 'organization_id') AS has_col,
           EXISTS (SELECT 1 FROM pg_policies p
                    WHERE p.tablename = c.relname
                      AND p.policyname <> :harness)           AS has_policy
      FROM pg_class c
      JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname = 'public' AND c.relkind = 'r'
"""


def missing_tenancy(rows) -> list[str]:
    """The tables of ``LIVE_CATALOG_SQL`` that lack a part of their tenancy.

    H3.3 (handover §H3.3, D120.3): subtract HOMONYM_BLOCKED too, the same set
    the generator scopes (`main()`: discover - EXEMPT - HOMONYM_BLOCKED). A
    homonym table is tracked apart: `test_tenancy_boundary.py` holds the
    partition, and the generator refuses a new homonym. It is not a promotion
    failure. Fence:
    `test_the_live_catalog_gate_subtracts_the_homonym_map` (DB-free).
    """
    gen = _generator()
    return sorted(
        r["table_name"] for r in rows
        if r["table_name"] not in gen.EXEMPT
        and r["table_name"] not in gen.HOMONYM_BLOCKED
        and not (r["has_col"] and r["rls_enabled"] and r["rls_forced"] and r["has_policy"])
    )


@_needs_db
@pytest.mark.asyncio
async def test_live_catalog_has_column_force_and_policy() -> None:
    from acb_common.db import get_db
    from sqlalchemy import text

    from tests.unit._tenant_ladder import HARNESS_POLICY

    session = await get_db()
    try:
        rows = (await session.execute(
            text(LIVE_CATALOG_SQL), {"harness": HARNESS_POLICY})).mappings().all()
    finally:
        await session.close()
    bad = missing_tenancy(rows)
    assert not bad, f"tables missing tenant scoping in the live catalog: {bad}"


def test_the_live_catalog_gate_subtracts_the_homonym_map() -> None:
    """H3.3 (D120.3), DB-free: the live gate subtracts BOTH generator maps.

    The generator scopes ``discover - EXEMPT - HOMONYM_BLOCKED``. A gate that
    subtracts only ``EXEMPT`` can never go green on a faithful promotion while
    the homonym map holds a table. R7 name: ``live-gate-subtracts-homonyms``.
    """
    import inspect

    src = inspect.getsource(missing_tenancy)
    assert 'not in gen.EXEMPT' in src
    assert 'not in gen.HOMONYM_BLOCKED' in src, (
        "the live-catalog gate no longer subtracts HOMONYM_BLOCKED (H3.3)"
    )


@_needs_db
@pytest.mark.asyncio
async def test_app_role_cannot_bypass_rls() -> None:
    """A superuser, a BYPASSRLS role, or the table owner all read every tenant.
    FORCE handles the owner; this catches the other two."""
    from acb_common.db import get_db
    from sqlalchemy import text

    session = await get_db()
    try:
        row = (await session.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
        ))).first()
    finally:
        await session.close()
    assert row is not None
    assert not row[0], "the app connects as a SUPERUSER — RLS does not apply to it"
    assert not row[1], "the app role has BYPASSRLS — RLS does not apply to it"


@pytest.mark.parametrize("table", ["mail_suppressions", "mail_optout_links"])
def test_the_mail_suppression_tables_are_tenant_scoped(table: str) -> None:
    """CRM-FORMS S13a (task 5348, ``crm_conversational.md`` S13 build notes,
    migration 633). The suppression list and the opt-out links hold the
    address hashes of one organization, and a public door writes them. Neither
    may be exempt, and the committed policy phase must carry each (R5)."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


def test_the_crm_form_mails_table_is_tenant_scoped() -> None:
    """CRM-FORMS S13b (task 5349, ``crm_conversational.md`` S13 build notes,
    migration 644). A queue row holds the address of an outside person and
    the mailbox that mails them. It may never be exempt, and the committed
    policy phase must carry it (R5). Mutation: remove the table from
    ``generated/04``, and this fails."""
    gen = _generator()
    assert "crm_form_mails" in gen.discover_tables()
    assert "crm_form_mails" not in gen.EXEMPT
    assert "crm_form_mails" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert "ALTER TABLE crm_form_mails FORCE  ROW LEVEL SECURITY" in policies


@pytest.mark.parametrize("table", ["data_sets", "data_set_rows"])
def test_the_dataset_tables_are_tenant_scoped(table: str) -> None:
    """WS-DATA DATA-2a (task 5408, ``datasets.md`` §5.2, migration 646). A
    dataset holds rows that one member fetched from a source of the org.
    Neither table may be exempt, and the committed policy phase must carry
    each (R5)."""
    gen = _generator()
    assert table in gen.discover_tables()
    assert table not in gen.EXEMPT
    assert table not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8",
    )
    assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in policies


def test_the_org_group_table_is_tenant_scoped() -> None:
    """Task 6061b. ``org_group`` holds the teams of one organization, and a slug
    is unique only inside it. So it must never be exempt again, and the
    committed policy phase must carry it (R5). Migration 776 puts the policy
    on a live box. Mutation: put the table back in ``EXEMPT``, or remove it
    from ``generated/04``, and this fails."""
    gen = _generator()
    assert "org_group" in gen.discover_tables()
    assert "org_group" not in gen.EXEMPT
    assert "org_group" not in gen.HOMONYM_BLOCKED
    policies = (_REPO / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8")
    assert "ALTER TABLE org_group FORCE  ROW LEVEL SECURITY" in policies
    assert "CREATE POLICY org_group_tenant_isolation ON org_group" in policies
    migration = next((_REPO / "infra" / "postgres").glob("[0-9]*_org_group_force_rls.sql"))
    sql = migration.read_text(encoding="utf-8")
    assert "ALTER TABLE org_group FORCE  ROW LEVEL SECURITY" in sql
    assert "CREATE POLICY org_group_tenant_isolation ON org_group" in sql
