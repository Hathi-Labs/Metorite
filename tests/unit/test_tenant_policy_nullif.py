"""AROH-1e (task 4420): every NEW tenant policy reads an empty setting as no tenant.

The live policies read ``app.tenant_id`` as
``NULLIF(current_setting('app.tenant_id', true), '')::uuid``. Migration 608
moved the old ones. These fences keep a new one from bringing the old form
back:

* A connection that bound a tenant once reads ``''`` after the commit, never
  NULL. ``''::uuid`` raises 22P02, so an old-form policy breaks an unbound read
  on a reused connection, and the whole R8 template build on Cloud SQL, where
  FORCE RLS binds the owner.
* A file with a LOWER number than 608 that merges after it still runs after
  608 on production (the runner's ledger applies each new file once). So the
  fence is not "files above 608". It is "every file that is not on the frozen
  list below".

Hermetic: it reads files only. The R8 half is
``test_tenant_policy_empty_setting_r8.py``.

⚠️ **Advisory, not fenced (R7):** a predicate that a plpgsql VARIABLE holds,
as in ``EXECUTE format('CREATE POLICY %I ON %I USING (%s)', p, t, pred)``,
is out of reach of a text scan. Write the NULLIF form there too. The R8
census of ``test_tenant_policy_empty_setting_r8.py`` catches it on the
built schema.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.unit.test_tenant_coverage import _generator

OPEN_READ = _generator().OPEN_READ

_ROOT = Path(__file__).resolve().parents[2]
_LADDER = _ROOT / "infra" / "postgres"
_GENERATED = _LADDER / "generated"
#: Found by name: the number changes when a merge renumbers it (R1).
_NULLIF_MIGRATION = next(_LADDER.glob("[0-9]*_tenant_policy_nullif.sql"))

_COMMENT = re.compile(r"--[^\n]*")
#: One policy statement: from CREATE/ALTER POLICY to the next semicolon. Inside
#: ``EXECUTE format('CREATE POLICY ...', ...)`` that span still holds the
#: predicate, with its quotes doubled (``241_crm_tenancy.sql``).
_POLICY = re.compile(r"\b(?:CREATE|ALTER)\s+POLICY\b[^;]*;", re.I | re.S)
#: ``pg_catalog.`` and a ``::text`` cast are optional: 276, 466, 467 and 550
#: write the schema, and a deparsed copy carries the casts.
_SETTING = (r"(?:pg_catalog\.)?current_setting\(\s*'+app\.tenant_id'+(?:::text)?"
            r"\s*,\s*true\s*\)")
_NULLIF = re.compile(
    r"NULLIF\(\s*" + _SETTING + r"\s*,\s*'+(?:::text)?\s*\)", re.I)
_ANY_READ = re.compile(r"current_setting\(\s*'+app\.tenant_id", re.I)
_NAME = re.compile(
    r"\bCREATE\s+POLICY\s+(?:IF\s+NOT\s+EXISTS\s+)?\"?(\w+)\"?\s+ON\s+"
    r"(?:public\.)?\"?(\w+)", re.I)
_LISTED = re.compile(r"acb_tenant_policy_nullif\('(\w+)', '(\w+)'\)")

#: The files that held an old-form policy when 608 merged (2026-12-01). They
#: are history: the runner runs them again only when their checksum changes,
#: and each one guards its policy, so a rerun keeps 608's form (the diff
#: review re-ran all of them after 608). 608 moves what they made. Many tests
#: pin their text, so they stay as they are. NEVER add a file here: write the
#: new policy in the NULLIF form.
_FROZEN_OLD_FORM = frozenset({
    "203_projects_project_watchers.sql", "204_projects_reports.sql",
    "205_projects_report_recipients.sql", "219_pm_import_runs.sql",
    "228_maf_agent_session.sql", "231_email_insights.sql",
    "235_whatsapp_member_links.sql", "237_chat_pending_ask.sql",
    "238_whatsapp_bot_messages.sql", "241_crm_tenancy.sql",
    "242_whatsapp_pending_acts.sql", "243_crm_settings.sql",
    "244_crm_mirror_columns.sql", "245_integration_connections.sql",
    "246_crm_sync_runs.sql", "247_crm_source_profiles_pipelines.sql",
    "248_agent_access_tokens.sql", "250_crm_views.sql",
    "251_crm_module_records.sql", "253_crm_field_rules.sql",
    "255_pm_task_refs.sql", "258_my_day_card_state.sql",
    "260_crm_field_studio.sql", "261_crm_convert_mapping.sql",
    "262_my_day_judgments.sql", "264_email_mailbox_purges.sql",
    "266_reach_outbox.sql", "267_pm_agent_runs.sql", "268_artifacts.sql",
    "271_reach_requests.sql", "272_knowledge_pages.sql", "273_kb_chunks.sql",
    "274_crm_field_fill.sql", "277_crm_mapping_plans.sql",
    "278_crm_note_labels.sql", "279_crm_note_vectors.sql",
    "281_crm_digests.sql", "283_crm_business_rules.sql",
    "290_email_scheduled_sends.sql", "291_kb_page_icon_favorites.sql",
    "292_kb_page_proposals.sql", "293_kb_gaps.sql",
    "296_email_shared_mailbox.sql", "300_kb_sources.sql",
    "301_kb_entities.sql", "305_pm_agent_run_strands.sql",
    "306_push_subscriptions.sql", "307_reminders.sql", "308_kb_sync.sql",
    "309_kb_node_access.sql", "312_jobs.sql", "313_unattended_ledger.sql",
    "315_brief_runs.sql", "320_studio_skills.sql", "323_studio_objects.sql",
    "324_package_registry.sql", "325_goal_records.sql",
    "331_calendar_entries.sql", "332_pm_decisions.sql",
    "339_pm_project_authorities.sql", "340_pm_agent_guidance.sql",
    "341_crm_change_log.sql", "366_package_field_value.sql",
    "372_pm_cycles.sql", "378_email_signature_images.sql",
    "383_pm_project_updates.sql", "384_pm_templates.sql",
    "386_crm_lead_pipelines.sql", "393_email_signature_settings.sql",
    "402_pm_epic_contracts.sql", "404_pm_agent_policies.sql",
    "426_calendar_task_links.sql", "431_studio_record_changes.sql",
    "435_studio_org_usage.sql", "438_studio_batches.sql",
    "441_studio_saved_views.sql", "444_studio_autonumber.sql",
    "449_integration_attention.sql", "450_chat_session_member.sql",
    "451_chat_topic.sql", "455_studio_mcp_tool_approvals.sql",
    "459_chat_card_record.sql", "461_chat_join_log.sql",
    "464_connection_semantic_models.sql", "466_failure_store.sql",
    "468_studio_skill_runs.sql", "477_pm_project_sequences.sql",
    "504_tool_gaps.sql", "506_user_tool_runs.sql", "509_focus_sessions.sql",
    "510_member_action.sql", "511_kb_documents.sql",
    "523_studio_record_files.sql", "538_pm_release_events.sql",
    "539_agent_box_health.sql", "541_pm_task_vectors.sql",
    "557_pm_github_writeback.sql", "558_pm_alignment_findings.sql",
    "559_pm_agent_dispatches.sql", "560_pm_github_issues.sql",
    "562_wa_org_numbers_event_ledger.sql", "575_pm_agent_dispatch_runs.sql",
    # Merged on main while PR 3359 waited (2026-12-02); 608 lists its policy.
    "591_api_org_templates.sql",
    # Merged on main while PR 3359 waited (2026-12-02); 608 lists its policy.
    "596_studio_draft_revisions.sql",
    # Merged on main while PR 3359 waited (2026-12-04); 608 lists its policy.
    "607_public_doors.sql",
})


def _old_form_statements(sql: str) -> list[str]:
    """Each policy statement that reads app.tenant_id without NULLIF."""
    sql = _COMMENT.sub("", sql)
    return [m.group(0) for m in _POLICY.finditer(sql)
            if _ANY_READ.search(_NULLIF.sub("", m.group(0)))]


def _numbered() -> list[Path]:
    return sorted(_LADDER.glob("[0-9]*_*.sql"), key=lambda p: int(p.name.split("_")[0]))


# ── The scanner itself ──────────────────────────────────────────────────────


@pytest.mark.parametrize("sql", [
    "CREATE POLICY p ON t USING (organization_id = "
    "current_setting('app.tenant_id', true)::uuid);",
    "ALTER POLICY p ON t WITH CHECK (organization_id = "
    "CAST(current_setting('app.tenant_id', true) AS uuid));",
    # the format() form of 241, with doubled quotes
    "EXECUTE format('CREATE POLICY %I ON %I USING (organization_id = '\n"
    "    '  current_setting(''app.tenant_id'', true)::uuid)', policy, t);",
])
def test_the_scanner_sees_the_old_form(sql: str) -> None:
    assert _old_form_statements(sql)


@pytest.mark.parametrize("sql", [
    "CREATE POLICY p ON t USING (organization_id = "
    "NULLIF(current_setting('app.tenant_id', true), '')::uuid) WITH CHECK "
    "(organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);",
    "EXECUTE format('CREATE POLICY %I ON %I USING (organization_id = '\n"
    "    'NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid)', p, t);",
    "CREATE POLICY d ON t FOR SELECT TO acb_definer USING (true);",
    # the schema-qualified house style, and a deparsed copy with its casts
    "CREATE POLICY p ON t USING (organization_id = "
    "NULLIF(pg_catalog.current_setting('app.tenant_id', true), '')::uuid);",
    "CREATE POLICY p ON t USING ((organization_id = (NULLIF(current_setting("
    "'app.tenant_id'::text, true), ''::text))::uuid));",
    # a column DEFAULT is not a policy
    "ALTER TABLE t ADD COLUMN organization_id uuid "
    "DEFAULT current_setting('app.tenant_id', true)::uuid;",
    # a comment is not a policy
    "-- CREATE POLICY p ON t USING (current_setting('app.tenant_id', true)::uuid);",
])
def test_the_scanner_passes_the_new_form(sql: str) -> None:
    assert not _old_form_statements(sql)


# ── The fences ──────────────────────────────────────────────────────────────


def test_no_new_numbered_file_writes_the_old_form() -> None:
    offenders = {
        p.name: stmts[0][:160]
        for p in _numbered()
        if p.name not in _FROZEN_OLD_FORM
        and (stmts := _old_form_statements(p.read_text(encoding="utf-8")))
    }
    assert not offenders, (
        "A tenant policy must read the setting as "
        "NULLIF(current_setting('app.tenant_id', true), '')::uuid, because a "
        "reused connection reads '' and ''::uuid raises (task 4420). Fix: "
        f"{offenders}")


def test_the_frozen_list_names_only_files_that_exist_and_need_it() -> None:
    names = {p.name for p in _numbered()}
    assert names >= _FROZEN_OLD_FORM, sorted(_FROZEN_OLD_FORM - names)
    stale = sorted(n for n in _FROZEN_OLD_FORM
                   if not _old_form_statements((_LADDER / n).read_text(encoding="utf-8")))
    assert not stale, f"these files no longer hold the old form; drop them: {stale}"


def test_every_generated_file_uses_the_nullif_form() -> None:
    for path in sorted(_GENERATED.glob("*.sql")):
        assert not _old_form_statements(path.read_text(encoding="utf-8")), path.name


def test_the_generator_writes_the_nullif_form() -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "gen_tenant_migration", _ROOT / "scripts" / "gen_tenant_migration.py")
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    expected = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"
    assert expected == gen.TENANT_PREDICATE_RHS
    out = gen.gen_policies(["some_table"])
    assert out.count(gen.TENANT_PREDICATE_RHS) == 2
    assert not _old_form_statements(out)


def test_the_nullif_migration_lists_every_literal_old_form_policy() -> None:
    """A policy that 608 does not name keeps the old form on production.

    The policies that ``EXECUTE format(...)`` makes have no literal name. The
    list of 608 came from a full build, so it holds them, and its last block
    WARNs about any that it missed.
    """
    listed = {(t, p) for t, p in _LISTED.findall(_NULLIF_MIGRATION.read_text(encoding="utf-8"))}
    missing = set()
    for name in sorted(_FROZEN_OLD_FORM):
        for stmt in _old_form_statements((_LADDER / name).read_text(encoding="utf-8")):
            m = _NAME.search(stmt)
            if m and (m.group(2), m.group(1)) not in listed:
                missing.add((name, m.group(2), m.group(1)))
    assert not missing, sorted(missing)


def test_the_nullif_migration_lists_every_generated_policy() -> None:
    sql = (_GENERATED / "04_policies.sql").read_text(encoding="utf-8")
    made = {(t, p) for p, t in _NAME.findall(sql)}
    listed = set(_LISTED.findall(_NULLIF_MIGRATION.read_text(encoding="utf-8")))
    # A table that a LATER migration makes cannot be in the list of 608, which
    # is applied and frozen. Its policy must be in the NULLIF form in both
    # places: the generated file and the numbered migration after 608.
    first = int(_NULLIF_MIGRATION.name.split("_")[0])
    later = "".join(
        _COMMENT.sub("", f.read_text(encoding="utf-8"))
        for f in sorted(_LADDER.glob("[0-9]*.sql"))
        if int(f.name.split("_")[0]) > first
    )
    unlisted = {
        (t, p) for t, p in made - listed
        if not (_nullif_form_only(sql, t, p) and _nullif_form_only(later, t, p))
        # The open SELECT policy of an OPEN_READ table reads no setting (SGN-3).
        # test_organization_domain_source.py holds its text and the list.
        and not (t in OPEN_READ and p == f"{t}_open_read")
    }
    assert made and not unlisted, sorted(unlisted)


def _nullif_form_only(sql: str, table: str, policy: str) -> bool:
    """``policy`` of ``table`` is in ``sql``, and every copy uses NULLIF in
    USING and in WITH CHECK."""
    found = re.findall(
        rf"CREATE POLICY {policy} ON (?:public\.)?{table}\b[^;]*;", sql)
    want = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"
    return bool(found) and all(
        s.count(want) == 2 and s.count("current_setting(") == 2 for s in found)


def test_a_later_table_must_use_the_nullif_form() -> None:
    good = ("CREATE POLICY p ON t USING (organization_id = NULLIF(current_setting("
            "'app.tenant_id', true), '')::uuid) WITH CHECK (organization_id = NULLIF("
            "current_setting('app.tenant_id', true), '')::uuid);")
    old = good.replace("NULLIF(", "(").replace(", '')", ")")
    assert _nullif_form_only(good, "t", "p")
    assert not _nullif_form_only(old, "t", "p")
    assert not _nullif_form_only(good + old, "t", "p")
    assert not _nullif_form_only("", "t", "p")


def test_the_nullif_migration_takes_one_table_lock_at_a_time() -> None:
    """Each policy is one top-level SELECT, so psql commits each alone (491)."""
    sql = _NULLIF_MIGRATION.read_text(encoding="utf-8")
    body = _COMMENT.sub("", sql)
    assert not re.search(r"^\s*BEGIN\s*;", body, re.M | re.I)
    assert "pg_temp.acb_tenant_policy_nullif" in body
    assert len(_LISTED.findall(body)) == len(set(_LISTED.findall(body))) == 274
    assert "CREATE OR REPLACE FUNCTION pg_temp." in body
    assert "public.acb_tenant_policy_nullif" not in body
