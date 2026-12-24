-- ============================================================================
-- 608_tenant_policy_nullif.sql — an empty app.tenant_id never breaks a tenant
-- policy.
--
-- What: every tenant policy reads
--         NULLIF(current_setting('app.tenant_id', true), '')::uuid
--       in place of
--         current_setting('app.tenant_id', true)::uuid
--       in USING and in WITH CHECK. Nothing else in a policy changes.
-- Why:  Metorite task 4420 (AROH-1e, epic 4236). Found by AROH-1 (task 4238).
--
-- ── The defect ──────────────────────────────────────────────────────────────
--
-- A connection that never set app.tenant_id reads NULL, so the policy matches
-- no row. But after a connection binds a tenant once (set_config(..., true))
-- and commits, the setting reads '' for the rest of the life of that
-- connection. RESET and set_config(NULL) give '' too (measured, PG16). Then
-- ''::uuid raises 22P02 "invalid input syntax for type uuid". So the same
-- unbound statement gave 0 rows on a new connection and an error on a reused
-- one.
--
-- A superuser or BYPASSRLS role never meets it, because no policy applies to
-- it. On Cloud SQL no role has BYPASSRLS, so FORCE RLS binds the owner, and
-- the R8 template build failed at the pre-check of 282.
--
-- ── What changes, and for whom ──────────────────────────────────────────────
--
--   * A role that bypasses RLS (the Supabase owner): nothing. No policy
--     applies to it.
--   * A role that RLS binds (acb_app, the Cloud SQL owner): with an empty
--     setting, a read returns 0 rows and an UPDATE or DELETE changes 0 rows,
--     as with NULL today. An INSERT that names organization_id is refused by
--     WITH CHECK (42501). An INSERT that leaves it out still raises 22P02 from
--     the column DEFAULT, which this file does not change.
--   * No policy admits a row that it did not admit before: NULL = x is never
--     true.
--
-- ── How it runs ─────────────────────────────────────────────────────────────
--
--   * ALTER POLICY, not DROP and CREATE: the name, the command, the roles and
--     PERMISSIVE stay, and no moment exists with no policy.
--   * One top-level SELECT for each policy. apply_migrations.sh pipes the file
--     to psql in autocommit, so each SELECT is its own transaction and holds
--     ONE table lock (ACCESS EXCLUSIVE, for an instant), under the runner's
--     lock_timeout. This is the lesson of 491: one transaction that held ten
--     table locks deadlocked (40P01), and the runner retries only a lock
--     timeout.
--   * The helper changes a clause only when its text is exactly the old form.
--     A policy that is not there (production has 148 of these 274, because
--     generated/ phase 4 is not applied there) is a no-op and takes no lock.
--     A policy already in the new form is a no-op. So the file is idempotent,
--     and a retry after a lock timeout is safe.
--   * The helper lives in pg_temp. It ends with the session, and no function
--     stays in public.
--   * The last block only REPORTS: a WARNING names each policy in any schema
--     that still reads app.tenant_id without NULLIF. It takes no lock.
--     apply_migrations.sh shows psql's output only on a failure, so nobody
--     sees that WARNING in a deploy. After the release, run this check as
--     the delivery evidence. It must return 0:
--       SELECT count(*) FROM pg_policies
--        WHERE (coalesce(qual, '') LIKE '%app.tenant_id%'
--               AND coalesce(qual, '') NOT LIKE '%NULLIF%')
--           OR (coalesce(with_check, '') LIKE '%app.tenant_id%'
--               AND coalesce(with_check, '') NOT LIKE '%NULLIF%');
--
-- ── The list ────────────────────────────────────────────────────────────────
--
-- The 274 policies of a full build (the numbered ladder, then generated/01 to
-- 04) on 2026-12-01, plus 591's
-- api_org_templates and 596's studio_draft_revisions (merged 2026-12-02), and
-- 607's public_doors (merged 2026-12-04).
-- Each is public.<table>_tenant_isolation, cmd ALL, role
-- public. A new policy after this file must use the NULLIF form:
-- tests/unit/test_tenant_policy_nullif.py fails otherwise.
-- ============================================================================

CREATE OR REPLACE FUNCTION pg_temp.acb_tenant_policy_nullif(p_table text, p_policy text)
RETURNS void
LANGUAGE plpgsql
AS $fn$
DECLARE
    old_expr CONSTANT text :=
        '(organization_id = (current_setting(''app.tenant_id''::text, true))::uuid)';
    new_expr CONSTANT text :=
        'organization_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid';
    v_qual  text;
    v_check text;
BEGIN
    SELECT pg_catalog.pg_get_expr(p.polqual, p.polrelid),
           pg_catalog.pg_get_expr(p.polwithcheck, p.polrelid)
      INTO v_qual, v_check
      FROM pg_catalog.pg_policy p
      JOIN pg_catalog.pg_class c ON c.oid = p.polrelid
      JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname = 'public'
       AND c.relname = p_table
       AND p.polname = p_policy;
    IF NOT FOUND THEN
        RETURN;                       -- not on this database: no lock taken
    END IF;
    IF v_qual = old_expr AND v_check = old_expr THEN
        EXECUTE format('ALTER POLICY %I ON public.%I USING (%s) WITH CHECK (%s)',
                       p_policy, p_table, new_expr, new_expr);
    ELSIF v_qual = old_expr THEN
        EXECUTE format('ALTER POLICY %I ON public.%I USING (%s)',
                       p_policy, p_table, new_expr);
    ELSIF v_check = old_expr THEN
        EXECUTE format('ALTER POLICY %I ON public.%I WITH CHECK (%s)',
                       p_policy, p_table, new_expr);
    END IF;
END
$fn$;

SELECT pg_temp.acb_tenant_policy_nullif('access_request', 'access_request_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('action_item', 'action_item_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('agent_avatars', 'agent_avatars_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('agent_blob', 'agent_blob_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('agent_box_health', 'agent_box_health_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('agent_connection', 'agent_connection_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('agent_file_history', 'agent_file_history_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('agent_run', 'agent_run_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('agent_skill_setting', 'agent_skill_setting_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('api_org_templates', 'api_org_templates_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('app_audit', 'app_audit_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('app_data', 'app_data_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('app_files', 'app_files_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('app_grants', 'app_grants_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('app_pins', 'app_pins_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('app_tool_grants', 'app_tool_grants_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('app_user', 'app_user_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('app_versions', 'app_versions_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('apps', 'apps_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('artifact_member', 'artifact_member_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('artifact_shares', 'artifact_shares_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('artifacts', 'artifacts_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('attachments', 'gtd_attachments_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('audit_event', 'audit_event_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('brief_claims', 'brief_claims_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('brief_runs', 'brief_runs_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('calendar_day_state', 'gtd_day_state_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('calendar_entries', 'calendar_entries_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('calendar_entry_attendees', 'calendar_entry_attendees_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('calendar_rollover_log', 'gtd_rollover_log_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('calendar_task_links', 'calendar_task_links_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('chat_card_record', 'chat_card_record_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('chat_join_log', 'chat_join_log_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('chat_message', 'chat_message_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('chat_pending_ask', 'chat_pending_ask_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('chat_session', 'chat_session_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('chat_session_agent', 'chat_session_agent_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('chat_session_member', 'chat_session_member_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('chat_session_participant', 'chat_session_participant_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('chat_topic', 'chat_topic_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('connection_semantic_models', 'connection_semantic_models_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('copilot_config', 'copilot_config_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('copilot_event', 'copilot_event_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_activities', 'crm_activities_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_auto_lead_cursors', 'crm_auto_lead_cursors_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_business_rules', 'crm_business_rules_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_change_log', 'crm_change_log_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_companies', 'crm_organizations_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_contacts', 'crm_contacts_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_convert_mappings', 'crm_convert_mappings_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_deal_contacts', 'crm_deal_contacts_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_deal_statuses', 'crm_deal_statuses_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_deals', 'crm_deals_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_digests', 'crm_digests_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_field_defs', 'crm_field_defs_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_field_fill', 'crm_field_fill_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_field_rules', 'crm_field_rules_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_field_sections', 'crm_field_sections_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_lead_pipeline_stages', 'crm_lead_pipeline_stages_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_lead_statuses', 'crm_lead_statuses_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_leads', 'crm_leads_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_lost_reasons', 'crm_lost_reasons_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_mapping_plans', 'crm_mapping_plans_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_module_records', 'crm_module_records_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_note_labels', 'crm_note_labels_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_note_vectors', 'crm_note_vectors_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_pipeline_stages', 'crm_pipeline_stages_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_pipelines', 'crm_pipelines_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_settings', 'crm_settings_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_source_profiles', 'crm_source_profiles_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_status_changes', 'crm_status_changes_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_sync_cursors', 'crm_sync_cursors_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_sync_runs', 'crm_sync_runs_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_views', 'crm_views_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('crm_zoho_tombstones', 'crm_zoho_tombstones_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('custom_api_definitions', 'custom_api_definitions_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('customer', 'customer_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('deal', 'deal_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('dynamic_agents', 'dynamic_agents_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_accounts', 'email_accounts_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_actions', 'email_actions_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_ai_drafts', 'email_ai_drafts_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_assistant_settings', 'email_assistant_settings_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_attachments', 'email_attachments_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_cold_senders', 'email_cold_senders_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_contacts', 'email_contacts_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_embeddings', 'email_embeddings_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_executed_rules', 'email_executed_rules_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_folders', 'email_folders_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_insights', 'email_insights_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_knowledge', 'email_knowledge_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_learned_patterns', 'email_learned_patterns_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_mailbox_grants', 'email_mailbox_grants_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_mailbox_member_prefs', 'email_mailbox_member_prefs_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_mailbox_purges', 'email_mailbox_purges_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_messages', 'email_messages_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_newsletters', 'email_newsletters_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_rule_guidance', 'email_rule_guidance_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_rule_patterns', 'email_rule_patterns_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_rules', 'email_rules_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_scheduled_sends', 'email_scheduled_sends_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_send_log', 'email_send_log_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_senders', 'email_senders_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_signature_images', 'email_signature_images_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_signature_settings', 'email_signature_settings_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_sync_log', 'email_sync_log_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_thread_assignments', 'email_thread_assignments_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_thread_status', 'email_thread_status_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('email_voice_profiles', 'email_voice_profiles_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('failure_events', 'failure_events_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('failure_org_days', 'failure_org_days_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('focus_sessions', 'focus_sessions_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('goal_records', 'goal_records_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('integration_attention', 'integration_attention_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('integration_connections', 'integration_connections_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('jobs', 'jobs_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('kb_chunks', 'kb_chunks_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('kb_documents', 'kb_documents_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('kb_entities', 'kb_entities_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('kb_favorites', 'kb_favorites_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('kb_gaps', 'kb_gaps_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('kb_links', 'kb_links_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('kb_node_access', 'kb_node_access_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('kb_page_proposals', 'kb_page_proposals_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('kb_page_versions', 'kb_page_versions_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('kb_pages', 'kb_pages_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('kb_source_includes', 'kb_source_includes_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('kb_source_nodes', 'kb_source_nodes_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('kb_sources', 'kb_sources_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('kb_space_grants', 'kb_space_grants_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('kb_spaces', 'kb_spaces_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('kb_sync_cursors', 'kb_sync_cursors_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('kb_sync_runs', 'kb_sync_runs_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('live_session', 'live_session_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('maf_agent_session', 'maf_agent_session_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('meeting', 'meeting_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('meeting_bot', 'meeting_bot_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('meeting_note', 'meeting_note_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('meeting_recording', 'meeting_recording_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('member_action', 'member_action_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('message', 'message_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('my_day_card_state', 'my_day_card_state_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('my_day_judgments', 'my_day_judgments_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('my_tasks_horizons', 'gtd_horizons_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('my_tasks_reviews', 'gtd_reviews_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('notes_glossary', 'notes_glossary_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('org_group_member', 'org_group_member_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('org_role_permission', 'org_role_permission_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('org_settings', 'org_settings_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('package_contribution', 'package_contribution_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('package_field_value', 'package_field_value_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('package_install', 'package_install_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pending_actions', 'pending_actions_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pending_commit', 'pending_commit_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('people', 'gtd_people_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('people_absences', 'gtd_person_absences_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('people_credentials', 'gtd_person_credentials_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('people_resumes', 'gtd_person_resumes_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('people_skills', 'gtd_person_skills_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('person', 'person_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('plugins', 'plugins_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_activities', 'pm_activities_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_agent_dispatch_runs', 'pm_agent_dispatch_runs_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_agent_dispatches', 'pm_agent_dispatches_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_agent_guidance', 'pm_agent_guidance_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_agent_policies', 'pm_agent_policies_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_agent_run_activities', 'pm_agent_run_activities_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_agent_run_strands', 'pm_agent_run_strands_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_agent_runs', 'pm_agent_runs_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_alignment_findings', 'pm_alignment_findings_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_custom_fields', 'pm_custom_fields_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_cycle_capacity', 'pm_cycle_capacity_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_cycle_committed', 'pm_cycle_committed_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_cycle_tasks', 'pm_cycle_tasks_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_cycles', 'pm_cycles_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_decisions', 'pm_decisions_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_epic_contracts', 'pm_epic_contracts_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_github_issues', 'pm_github_issues_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_github_repos', 'pm_github_repos_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_github_writeback', 'pm_github_writeback_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_import_runs', 'pm_import_runs_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_intake', 'pm_intake_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_notifications', 'pm_notifications_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_project_authorities', 'pm_project_authorities_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_project_grants', 'pm_project_grants_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_project_sequences', 'pm_project_sequences_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_project_updates', 'pm_project_updates_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_project_watchers', 'pm_project_watchers_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_projects', 'pm_projects_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_recurrences', 'pm_recurrences_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_release_events', 'pm_release_events_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_report_recipients', 'pm_report_recipients_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_reports', 'pm_reports_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_sequence_reservations', 'pm_sequence_reservations_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_tags', 'pm_tags_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_task_assignees', 'pm_task_assignees_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_task_attachments', 'pm_task_attachments_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_task_counters', 'pm_task_counters_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_task_links', 'pm_task_links_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_task_personal', 'pm_task_personal_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_task_refs', 'pm_task_refs_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_task_statuses', 'pm_task_statuses_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_task_tombstones', 'pm_task_tombstones_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_task_types', 'pm_task_types_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_task_vectors', 'pm_task_vectors_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_task_watchers', 'pm_task_watchers_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_tasks', 'pm_tasks_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_template_applies', 'pm_template_applies_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_templates', 'pm_templates_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_view_task_positions', 'pm_view_task_positions_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_view_user_state', 'pm_view_user_state_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('pm_views', 'pm_views_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('project', 'project_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('public_doors', 'public_doors_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('push_subscriptions', 'push_subscriptions_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('reach_outbox', 'reach_outbox_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('reach_requests', 'reach_requests_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('reach_signal_log', 'reach_signal_log_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('reminder_events', 'reminder_events_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('reminders', 'reminders_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('studio_batch_items', 'studio_batch_items_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('studio_batches', 'studio_batches_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('studio_draft_revisions', 'studio_draft_revisions_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('studio_mcp_tool_approvals', 'studio_mcp_tool_approvals_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('studio_object_counters', 'studio_object_counters_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('studio_object_fields', 'studio_object_fields_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('studio_objects', 'studio_objects_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('studio_org_usage', 'studio_org_usage_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('studio_record_changes', 'studio_record_changes_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('studio_record_files', 'studio_record_files_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('studio_record_hot', 'studio_record_hot_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('studio_records', 'studio_records_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('studio_saved_views', 'studio_saved_views_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('studio_skill_runs', 'studio_skill_runs_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('studio_skill_versions', 'studio_skill_versions_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('studio_skills', 'studio_skills_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('summary_run', 'summary_run_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('task', 'task_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('task_accounts', 'task_accounts_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('tool_gaps', 'tool_gaps_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('transcript_segment', 'transcript_segment_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('unattended_incidents', 'unattended_incidents_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('unattended_runs', 'unattended_runs_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('user_permission_override', 'user_permission_override_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('user_role', 'user_role_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('user_settings', 'gtd_settings_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('user_tool_runs', 'user_tool_runs_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('wa_accounts', 'wa_accounts_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('wa_ai_drafts', 'wa_ai_drafts_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('wa_categories', 'wa_categories_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('wa_chat_avatars', 'wa_chat_avatars_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('wa_chat_labels', 'wa_chat_labels_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('wa_chat_status', 'wa_chat_status_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('wa_chats', 'wa_chats_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('wa_commitments', 'wa_commitments_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('wa_contacts', 'wa_contacts_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('wa_event', 'wa_event_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('wa_group_summaries', 'wa_group_summaries_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('wa_labels', 'wa_labels_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('wa_media', 'wa_media_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('wa_message_embeddings', 'wa_message_embeddings_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('wa_messages', 'wa_messages_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('wa_saved_replies', 'wa_saved_replies_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('wa_sync_log', 'wa_sync_log_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('wa_templates', 'wa_templates_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('whatsapp_bot_messages', 'whatsapp_bot_messages_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('whatsapp_member_links', 'whatsapp_member_links_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('whatsapp_pending_acts', 'whatsapp_pending_acts_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('workflow_modules', 'workflow_modules_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('workflow_run_pauses', 'workflow_run_pauses_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('workflow_runs', 'workflow_runs_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('workflow_triggers', 'workflow_triggers_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('workflow_versions', 'workflow_versions_tenant_isolation');
SELECT pg_temp.acb_tenant_policy_nullif('workflows', 'workflows_tenant_isolation');

-- The report. It changes nothing, so it takes no table lock. A WARNING here
-- means a tenant policy that the list above did not know (another name, or a
-- server that prints the expression in another way). Fix it in a new file.
DO $report$
DECLARE
    left_over text;
BEGIN
    SELECT string_agg(format('%I.%I.%I', schemaname, tablename, policyname), ', '
                      ORDER BY schemaname, tablename, policyname)
      INTO left_over
      FROM pg_catalog.pg_policies
     WHERE (coalesce(qual, '') LIKE '%app.tenant_id%'
            AND coalesce(qual, '') NOT LIKE '%NULLIF%')
        OR (coalesce(with_check, '') LIKE '%app.tenant_id%'
            AND coalesce(with_check, '') NOT LIKE '%NULLIF%');
    IF left_over IS NOT NULL THEN
        RAISE WARNING '608: these policies still cast app.tenant_id without NULLIF: %',
            left_over;
    END IF;
END
$report$;
