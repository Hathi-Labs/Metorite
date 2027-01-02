-- ============================================================================
-- MT-1b · phase 4/4 policies — GENERATED, DO NOT EDIT BY HAND
-- ============================================================================
-- Regenerate with: uv run python scripts/gen_tenant_migration.py
-- Spec: project-docs/specs/saas_multitenancy.md §1.3 · MT-1b · WS-29 · D15
--
-- ENABLE + FORCE ROW LEVEL SECURITY + the policy. Instant — no scan. ⚠️ AND IT IS A CLIFF: the moment this applies, any connection that has not bound app.tenant_id reads ZERO ROWS. That is the fail-closed property working (§0.1). MT-1c must be deployed AND VERIFIED first, or the product goes dark.
--
-- Tables in this phase: 228
--
-- ⚠️ NOT a numbered migration. `apply_migrations.sh` does not replay this
-- directory. Promoting it is a deliberate act taken against a database in a
-- maintenance window — see the module docstring of the generator for the
-- outage that makes that non-negotiable.
-- ============================================================================


-- Four clauses, each load-bearing (saas_multitenancy_implementation.md §1.1):
--   ENABLE       turns the policy on for ordinary roles
--   FORCE        applies it to the table OWNER too — without this the
--                owner silently reads every tenant
--   USING        filters what a query can SEE
--   WITH CHECK   constrains what it can WRITE. Without it a tenant can
--                INSERT a row stamped with another tenant's id.
--   , true       makes an unset GUC return NULL (-> no rows) instead of
--                RAISING, so an unconverted path fails closed and quiet
--                rather than 500-ing everywhere at once.
--   NULLIF(, '') does the same for an EMPTY setting. A connection that
--                bound a tenant once reads '' after the commit, never
--                NULL, and ''::uuid raises (AROH-1e, task 4420).

ALTER TABLE access_request ENABLE ROW LEVEL SECURITY;
ALTER TABLE access_request FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS access_request_tenant_isolation ON access_request;
CREATE POLICY access_request_tenant_isolation ON access_request
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE action_item ENABLE ROW LEVEL SECURITY;
ALTER TABLE action_item FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS action_item_tenant_isolation ON action_item;
CREATE POLICY action_item_tenant_isolation ON action_item
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE agent_avatars ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_avatars FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS agent_avatars_tenant_isolation ON agent_avatars;
CREATE POLICY agent_avatars_tenant_isolation ON agent_avatars
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE agent_blob ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_blob FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS agent_blob_tenant_isolation ON agent_blob;
CREATE POLICY agent_blob_tenant_isolation ON agent_blob
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE agent_cloud_places ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_cloud_places FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS agent_cloud_places_tenant_isolation ON agent_cloud_places;
CREATE POLICY agent_cloud_places_tenant_isolation ON agent_cloud_places
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE agent_connection ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_connection FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS agent_connection_tenant_isolation ON agent_connection;
CREATE POLICY agent_connection_tenant_isolation ON agent_connection
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE agent_file_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_file_history FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS agent_file_history_tenant_isolation ON agent_file_history;
CREATE POLICY agent_file_history_tenant_isolation ON agent_file_history
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE agent_machine_marks ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_machine_marks FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS agent_machine_marks_tenant_isolation ON agent_machine_marks;
CREATE POLICY agent_machine_marks_tenant_isolation ON agent_machine_marks
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE agent_machine_outages ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_machine_outages FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS agent_machine_outages_tenant_isolation ON agent_machine_outages;
CREATE POLICY agent_machine_outages_tenant_isolation ON agent_machine_outages
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE agent_run ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_run FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS agent_run_tenant_isolation ON agent_run;
CREATE POLICY agent_run_tenant_isolation ON agent_run
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE agent_skill_setting ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_skill_setting FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS agent_skill_setting_tenant_isolation ON agent_skill_setting;
CREATE POLICY agent_skill_setting_tenant_isolation ON agent_skill_setting
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE api_org_templates ENABLE ROW LEVEL SECURITY;
ALTER TABLE api_org_templates FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS api_org_templates_tenant_isolation ON api_org_templates;
CREATE POLICY api_org_templates_tenant_isolation ON api_org_templates
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE app_audit ENABLE ROW LEVEL SECURITY;
ALTER TABLE app_audit FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS app_audit_tenant_isolation ON app_audit;
CREATE POLICY app_audit_tenant_isolation ON app_audit
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE app_data ENABLE ROW LEVEL SECURITY;
ALTER TABLE app_data FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS app_data_tenant_isolation ON app_data;
CREATE POLICY app_data_tenant_isolation ON app_data
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE app_files ENABLE ROW LEVEL SECURITY;
ALTER TABLE app_files FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS app_files_tenant_isolation ON app_files;
CREATE POLICY app_files_tenant_isolation ON app_files
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE app_grants ENABLE ROW LEVEL SECURITY;
ALTER TABLE app_grants FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS app_grants_tenant_isolation ON app_grants;
CREATE POLICY app_grants_tenant_isolation ON app_grants
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE app_pins ENABLE ROW LEVEL SECURITY;
ALTER TABLE app_pins FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS app_pins_tenant_isolation ON app_pins;
CREATE POLICY app_pins_tenant_isolation ON app_pins
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE app_tool_grants ENABLE ROW LEVEL SECURITY;
ALTER TABLE app_tool_grants FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS app_tool_grants_tenant_isolation ON app_tool_grants;
CREATE POLICY app_tool_grants_tenant_isolation ON app_tool_grants
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE app_user ENABLE ROW LEVEL SECURITY;
ALTER TABLE app_user FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS app_user_tenant_isolation ON app_user;
CREATE POLICY app_user_tenant_isolation ON app_user
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE app_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE app_versions FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS app_versions_tenant_isolation ON app_versions;
CREATE POLICY app_versions_tenant_isolation ON app_versions
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE apps ENABLE ROW LEVEL SECURITY;
ALTER TABLE apps FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS apps_tenant_isolation ON apps;
CREATE POLICY apps_tenant_isolation ON apps
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE audit_event ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_event FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS audit_event_tenant_isolation ON audit_event;
CREATE POLICY audit_event_tenant_isolation ON audit_event
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE calendar_entries ENABLE ROW LEVEL SECURITY;
ALTER TABLE calendar_entries FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS calendar_entries_tenant_isolation ON calendar_entries;
CREATE POLICY calendar_entries_tenant_isolation ON calendar_entries
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE calendar_entry_attendees ENABLE ROW LEVEL SECURITY;
ALTER TABLE calendar_entry_attendees FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS calendar_entry_attendees_tenant_isolation ON calendar_entry_attendees;
CREATE POLICY calendar_entry_attendees_tenant_isolation ON calendar_entry_attendees
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE calendar_task_links ENABLE ROW LEVEL SECURITY;
ALTER TABLE calendar_task_links FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS calendar_task_links_tenant_isolation ON calendar_task_links;
CREATE POLICY calendar_task_links_tenant_isolation ON calendar_task_links
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE chat_card_record ENABLE ROW LEVEL SECURITY;
ALTER TABLE chat_card_record FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS chat_card_record_tenant_isolation ON chat_card_record;
CREATE POLICY chat_card_record_tenant_isolation ON chat_card_record
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE chat_join_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE chat_join_log FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS chat_join_log_tenant_isolation ON chat_join_log;
CREATE POLICY chat_join_log_tenant_isolation ON chat_join_log
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE chat_message ENABLE ROW LEVEL SECURITY;
ALTER TABLE chat_message FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS chat_message_tenant_isolation ON chat_message;
CREATE POLICY chat_message_tenant_isolation ON chat_message
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE chat_pending_ask ENABLE ROW LEVEL SECURITY;
ALTER TABLE chat_pending_ask FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS chat_pending_ask_tenant_isolation ON chat_pending_ask;
CREATE POLICY chat_pending_ask_tenant_isolation ON chat_pending_ask
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE chat_session ENABLE ROW LEVEL SECURITY;
ALTER TABLE chat_session FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS chat_session_tenant_isolation ON chat_session;
CREATE POLICY chat_session_tenant_isolation ON chat_session
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE chat_session_agent ENABLE ROW LEVEL SECURITY;
ALTER TABLE chat_session_agent FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS chat_session_agent_tenant_isolation ON chat_session_agent;
CREATE POLICY chat_session_agent_tenant_isolation ON chat_session_agent
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE chat_session_member ENABLE ROW LEVEL SECURITY;
ALTER TABLE chat_session_member FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS chat_session_member_tenant_isolation ON chat_session_member;
CREATE POLICY chat_session_member_tenant_isolation ON chat_session_member
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE chat_session_participant ENABLE ROW LEVEL SECURITY;
ALTER TABLE chat_session_participant FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS chat_session_participant_tenant_isolation ON chat_session_participant;
CREATE POLICY chat_session_participant_tenant_isolation ON chat_session_participant
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE chat_topic ENABLE ROW LEVEL SECURITY;
ALTER TABLE chat_topic FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS chat_topic_tenant_isolation ON chat_topic;
CREATE POLICY chat_topic_tenant_isolation ON chat_topic
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE connection_semantic_models ENABLE ROW LEVEL SECURITY;
ALTER TABLE connection_semantic_models FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS connection_semantic_models_tenant_isolation ON connection_semantic_models;
CREATE POLICY connection_semantic_models_tenant_isolation ON connection_semantic_models
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE copilot_config ENABLE ROW LEVEL SECURITY;
ALTER TABLE copilot_config FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS copilot_config_tenant_isolation ON copilot_config;
CREATE POLICY copilot_config_tenant_isolation ON copilot_config
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE copilot_event ENABLE ROW LEVEL SECURITY;
ALTER TABLE copilot_event FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS copilot_event_tenant_isolation ON copilot_event;
CREATE POLICY copilot_event_tenant_isolation ON copilot_event
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_activities ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_activities FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_activities_tenant_isolation ON crm_activities;
CREATE POLICY crm_activities_tenant_isolation ON crm_activities
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_auto_lead_cursors ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_auto_lead_cursors FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_auto_lead_cursors_tenant_isolation ON crm_auto_lead_cursors;
CREATE POLICY crm_auto_lead_cursors_tenant_isolation ON crm_auto_lead_cursors
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_contacts ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_contacts FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_contacts_tenant_isolation ON crm_contacts;
CREATE POLICY crm_contacts_tenant_isolation ON crm_contacts
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_deal_contacts ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_deal_contacts FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_deal_contacts_tenant_isolation ON crm_deal_contacts;
CREATE POLICY crm_deal_contacts_tenant_isolation ON crm_deal_contacts
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_deal_statuses ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_deal_statuses FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_deal_statuses_tenant_isolation ON crm_deal_statuses;
CREATE POLICY crm_deal_statuses_tenant_isolation ON crm_deal_statuses
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_deals ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_deals FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_deals_tenant_isolation ON crm_deals;
CREATE POLICY crm_deals_tenant_isolation ON crm_deals
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_field_defs ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_field_defs FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_field_defs_tenant_isolation ON crm_field_defs;
CREATE POLICY crm_field_defs_tenant_isolation ON crm_field_defs
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_lead_statuses ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_lead_statuses FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_lead_statuses_tenant_isolation ON crm_lead_statuses;
CREATE POLICY crm_lead_statuses_tenant_isolation ON crm_lead_statuses
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_leads ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_leads FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_leads_tenant_isolation ON crm_leads;
CREATE POLICY crm_leads_tenant_isolation ON crm_leads
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_lost_reasons ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_lost_reasons FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_lost_reasons_tenant_isolation ON crm_lost_reasons;
CREATE POLICY crm_lost_reasons_tenant_isolation ON crm_lost_reasons
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_companies ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_companies FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_organizations_tenant_isolation ON crm_companies;
CREATE POLICY crm_organizations_tenant_isolation ON crm_companies
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_settings FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_settings_tenant_isolation ON crm_settings;
CREATE POLICY crm_settings_tenant_isolation ON crm_settings
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_status_changes ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_status_changes FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_status_changes_tenant_isolation ON crm_status_changes;
CREATE POLICY crm_status_changes_tenant_isolation ON crm_status_changes
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_sync_cursors ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_sync_cursors FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_sync_cursors_tenant_isolation ON crm_sync_cursors;
CREATE POLICY crm_sync_cursors_tenant_isolation ON crm_sync_cursors
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_sync_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_sync_runs FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_sync_runs_tenant_isolation ON crm_sync_runs;
CREATE POLICY crm_sync_runs_tenant_isolation ON crm_sync_runs
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_pipeline_stages ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_pipeline_stages FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_pipeline_stages_tenant_isolation ON crm_pipeline_stages;
CREATE POLICY crm_pipeline_stages_tenant_isolation ON crm_pipeline_stages
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_pipelines ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_pipelines FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_pipelines_tenant_isolation ON crm_pipelines;
CREATE POLICY crm_pipelines_tenant_isolation ON crm_pipelines
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_source_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_source_profiles FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_source_profiles_tenant_isolation ON crm_source_profiles;
CREATE POLICY crm_source_profiles_tenant_isolation ON crm_source_profiles
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_views ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_views FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_views_tenant_isolation ON crm_views;
CREATE POLICY crm_views_tenant_isolation ON crm_views
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_module_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_module_records FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_module_records_tenant_isolation ON crm_module_records;
CREATE POLICY crm_module_records_tenant_isolation ON crm_module_records
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_field_rules ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_field_rules FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_field_rules_tenant_isolation ON crm_field_rules;
CREATE POLICY crm_field_rules_tenant_isolation ON crm_field_rules
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_field_sections ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_field_sections FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_field_sections_tenant_isolation ON crm_field_sections;
CREATE POLICY crm_field_sections_tenant_isolation ON crm_field_sections
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_convert_mappings ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_convert_mappings FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_convert_mappings_tenant_isolation ON crm_convert_mappings;
CREATE POLICY crm_convert_mappings_tenant_isolation ON crm_convert_mappings
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_zoho_tombstones ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_zoho_tombstones FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_zoho_tombstones_tenant_isolation ON crm_zoho_tombstones;
CREATE POLICY crm_zoho_tombstones_tenant_isolation ON crm_zoho_tombstones
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE custom_api_definitions ENABLE ROW LEVEL SECURITY;
ALTER TABLE custom_api_definitions FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS custom_api_definitions_tenant_isolation ON custom_api_definitions;
CREATE POLICY custom_api_definitions_tenant_isolation ON custom_api_definitions
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE customer ENABLE ROW LEVEL SECURITY;
ALTER TABLE customer FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS customer_tenant_isolation ON customer;
CREATE POLICY customer_tenant_isolation ON customer
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE data_set_rows ENABLE ROW LEVEL SECURITY;
ALTER TABLE data_set_rows FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS data_set_rows_tenant_isolation ON data_set_rows;
CREATE POLICY data_set_rows_tenant_isolation ON data_set_rows
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE data_sets ENABLE ROW LEVEL SECURITY;
ALTER TABLE data_sets FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS data_sets_tenant_isolation ON data_sets;
CREATE POLICY data_sets_tenant_isolation ON data_sets
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE deal ENABLE ROW LEVEL SECURITY;
ALTER TABLE deal FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS deal_tenant_isolation ON deal;
CREATE POLICY deal_tenant_isolation ON deal
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE dynamic_agents ENABLE ROW LEVEL SECURITY;
ALTER TABLE dynamic_agents FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS dynamic_agents_tenant_isolation ON dynamic_agents;
CREATE POLICY dynamic_agents_tenant_isolation ON dynamic_agents
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_accounts FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_accounts_tenant_isolation ON email_accounts;
CREATE POLICY email_accounts_tenant_isolation ON email_accounts
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_actions ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_actions FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_actions_tenant_isolation ON email_actions;
CREATE POLICY email_actions_tenant_isolation ON email_actions
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_ai_drafts ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_ai_drafts FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_ai_drafts_tenant_isolation ON email_ai_drafts;
CREATE POLICY email_ai_drafts_tenant_isolation ON email_ai_drafts
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_assistant_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_assistant_settings FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_assistant_settings_tenant_isolation ON email_assistant_settings;
CREATE POLICY email_assistant_settings_tenant_isolation ON email_assistant_settings
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_attachment_texts ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_attachment_texts FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_attachment_texts_tenant_isolation ON email_attachment_texts;
CREATE POLICY email_attachment_texts_tenant_isolation ON email_attachment_texts
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_attachments ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_attachments FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_attachments_tenant_isolation ON email_attachments;
CREATE POLICY email_attachments_tenant_isolation ON email_attachments
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_cold_senders ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_cold_senders FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_cold_senders_tenant_isolation ON email_cold_senders;
CREATE POLICY email_cold_senders_tenant_isolation ON email_cold_senders
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_contacts ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_contacts FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_contacts_tenant_isolation ON email_contacts;
CREATE POLICY email_contacts_tenant_isolation ON email_contacts
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_embedding_bits ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_embedding_bits FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_embedding_bits_tenant_isolation ON email_embedding_bits;
CREATE POLICY email_embedding_bits_tenant_isolation ON email_embedding_bits
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_embeddings ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_embeddings FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_embeddings_tenant_isolation ON email_embeddings;
CREATE POLICY email_embeddings_tenant_isolation ON email_embeddings
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_executed_rules ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_executed_rules FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_executed_rules_tenant_isolation ON email_executed_rules;
CREATE POLICY email_executed_rules_tenant_isolation ON email_executed_rules
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_folders ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_folders FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_folders_tenant_isolation ON email_folders;
CREATE POLICY email_folders_tenant_isolation ON email_folders
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_insights ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_insights FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_insights_tenant_isolation ON email_insights;
CREATE POLICY email_insights_tenant_isolation ON email_insights
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_knowledge ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_knowledge FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_knowledge_tenant_isolation ON email_knowledge;
CREATE POLICY email_knowledge_tenant_isolation ON email_knowledge
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_learned_patterns ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_learned_patterns FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_learned_patterns_tenant_isolation ON email_learned_patterns;
CREATE POLICY email_learned_patterns_tenant_isolation ON email_learned_patterns
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_mailbox_purges ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_mailbox_purges FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_mailbox_purges_tenant_isolation ON email_mailbox_purges;
CREATE POLICY email_mailbox_purges_tenant_isolation ON email_mailbox_purges
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_messages FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_messages_tenant_isolation ON email_messages;
CREATE POLICY email_messages_tenant_isolation ON email_messages
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_newsletters ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_newsletters FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_newsletters_tenant_isolation ON email_newsletters;
CREATE POLICY email_newsletters_tenant_isolation ON email_newsletters
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_own_label_changes ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_own_label_changes FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_own_label_changes_tenant_isolation ON email_own_label_changes;
CREATE POLICY email_own_label_changes_tenant_isolation ON email_own_label_changes
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_rule_guidance ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_rule_guidance FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_rule_guidance_tenant_isolation ON email_rule_guidance;
CREATE POLICY email_rule_guidance_tenant_isolation ON email_rule_guidance
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_rule_patterns ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_rule_patterns FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_rule_patterns_tenant_isolation ON email_rule_patterns;
CREATE POLICY email_rule_patterns_tenant_isolation ON email_rule_patterns
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_rules ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_rules FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_rules_tenant_isolation ON email_rules;
CREATE POLICY email_rules_tenant_isolation ON email_rules
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_senders ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_senders FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_senders_tenant_isolation ON email_senders;
CREATE POLICY email_senders_tenant_isolation ON email_senders
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_sync_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_sync_log FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_sync_log_tenant_isolation ON email_sync_log;
CREATE POLICY email_sync_log_tenant_isolation ON email_sync_log
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_thread_counterparts ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_thread_counterparts FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_thread_counterparts_tenant_isolation ON email_thread_counterparts;
CREATE POLICY email_thread_counterparts_tenant_isolation ON email_thread_counterparts
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_thread_status ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_thread_status FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_thread_status_tenant_isolation ON email_thread_status;
CREATE POLICY email_thread_status_tenant_isolation ON email_thread_status
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_voice_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_voice_profiles FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_voice_profiles_tenant_isolation ON email_voice_profiles;
CREATE POLICY email_voice_profiles_tenant_isolation ON email_voice_profiles
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE attachments ENABLE ROW LEVEL SECURITY;
ALTER TABLE attachments FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS gtd_attachments_tenant_isolation ON attachments;
CREATE POLICY gtd_attachments_tenant_isolation ON attachments
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE calendar_day_state ENABLE ROW LEVEL SECURITY;
ALTER TABLE calendar_day_state FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS gtd_day_state_tenant_isolation ON calendar_day_state;
CREATE POLICY gtd_day_state_tenant_isolation ON calendar_day_state
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE my_tasks_horizons ENABLE ROW LEVEL SECURITY;
ALTER TABLE my_tasks_horizons FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS gtd_horizons_tenant_isolation ON my_tasks_horizons;
CREATE POLICY gtd_horizons_tenant_isolation ON my_tasks_horizons
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE people ENABLE ROW LEVEL SECURITY;
ALTER TABLE people FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS gtd_people_tenant_isolation ON people;
CREATE POLICY gtd_people_tenant_isolation ON people
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE people_absences ENABLE ROW LEVEL SECURITY;
ALTER TABLE people_absences FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS gtd_person_absences_tenant_isolation ON people_absences;
CREATE POLICY gtd_person_absences_tenant_isolation ON people_absences
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE people_credentials ENABLE ROW LEVEL SECURITY;
ALTER TABLE people_credentials FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS gtd_person_credentials_tenant_isolation ON people_credentials;
CREATE POLICY gtd_person_credentials_tenant_isolation ON people_credentials
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE people_resumes ENABLE ROW LEVEL SECURITY;
ALTER TABLE people_resumes FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS gtd_person_resumes_tenant_isolation ON people_resumes;
CREATE POLICY gtd_person_resumes_tenant_isolation ON people_resumes
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE people_skills ENABLE ROW LEVEL SECURITY;
ALTER TABLE people_skills FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS gtd_person_skills_tenant_isolation ON people_skills;
CREATE POLICY gtd_person_skills_tenant_isolation ON people_skills
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE my_tasks_reviews ENABLE ROW LEVEL SECURITY;
ALTER TABLE my_tasks_reviews FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS gtd_reviews_tenant_isolation ON my_tasks_reviews;
CREATE POLICY gtd_reviews_tenant_isolation ON my_tasks_reviews
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE calendar_rollover_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE calendar_rollover_log FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS gtd_rollover_log_tenant_isolation ON calendar_rollover_log;
CREATE POLICY gtd_rollover_log_tenant_isolation ON calendar_rollover_log
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_github_issues ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_github_issues FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_github_issues_tenant_isolation ON pm_github_issues;
CREATE POLICY pm_github_issues_tenant_isolation ON pm_github_issues
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_github_repos ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_github_repos FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_github_repos_tenant_isolation ON pm_github_repos;
CREATE POLICY pm_github_repos_tenant_isolation ON pm_github_repos
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_import_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_import_runs FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_import_runs_tenant_isolation ON pm_import_runs;
CREATE POLICY pm_import_runs_tenant_isolation ON pm_import_runs
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE maf_agent_session ENABLE ROW LEVEL SECURITY;
ALTER TABLE maf_agent_session FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS maf_agent_session_tenant_isolation ON maf_agent_session;
CREATE POLICY maf_agent_session_tenant_isolation ON maf_agent_session
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE user_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_settings FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS gtd_settings_tenant_isolation ON user_settings;
CREATE POLICY gtd_settings_tenant_isolation ON user_settings
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE integration_attention ENABLE ROW LEVEL SECURITY;
ALTER TABLE integration_attention FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS integration_attention_tenant_isolation ON integration_attention;
CREATE POLICY integration_attention_tenant_isolation ON integration_attention
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE integration_connections ENABLE ROW LEVEL SECURITY;
ALTER TABLE integration_connections FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS integration_connections_tenant_isolation ON integration_connections;
CREATE POLICY integration_connections_tenant_isolation ON integration_connections
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE live_session ENABLE ROW LEVEL SECURITY;
ALTER TABLE live_session FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS live_session_tenant_isolation ON live_session;
CREATE POLICY live_session_tenant_isolation ON live_session
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE mail_optout_links ENABLE ROW LEVEL SECURITY;
ALTER TABLE mail_optout_links FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mail_optout_links_tenant_isolation ON mail_optout_links;
CREATE POLICY mail_optout_links_tenant_isolation ON mail_optout_links
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE mail_suppressions ENABLE ROW LEVEL SECURITY;
ALTER TABLE mail_suppressions FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mail_suppressions_tenant_isolation ON mail_suppressions;
CREATE POLICY mail_suppressions_tenant_isolation ON mail_suppressions
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE meeting ENABLE ROW LEVEL SECURITY;
ALTER TABLE meeting FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS meeting_tenant_isolation ON meeting;
CREATE POLICY meeting_tenant_isolation ON meeting
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE meeting_bot ENABLE ROW LEVEL SECURITY;
ALTER TABLE meeting_bot FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS meeting_bot_tenant_isolation ON meeting_bot;
CREATE POLICY meeting_bot_tenant_isolation ON meeting_bot
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE meeting_note ENABLE ROW LEVEL SECURITY;
ALTER TABLE meeting_note FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS meeting_note_tenant_isolation ON meeting_note;
CREATE POLICY meeting_note_tenant_isolation ON meeting_note
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE meeting_recording ENABLE ROW LEVEL SECURITY;
ALTER TABLE meeting_recording FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS meeting_recording_tenant_isolation ON meeting_recording;
CREATE POLICY meeting_recording_tenant_isolation ON meeting_recording
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE message ENABLE ROW LEVEL SECURITY;
ALTER TABLE message FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS message_tenant_isolation ON message;
CREATE POLICY message_tenant_isolation ON message
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE notes_glossary ENABLE ROW LEVEL SECURITY;
ALTER TABLE notes_glossary FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS notes_glossary_tenant_isolation ON notes_glossary;
CREATE POLICY notes_glossary_tenant_isolation ON notes_glossary
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE org_group ENABLE ROW LEVEL SECURITY;
ALTER TABLE org_group FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS org_group_tenant_isolation ON org_group;
CREATE POLICY org_group_tenant_isolation ON org_group
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE org_group_member ENABLE ROW LEVEL SECURITY;
ALTER TABLE org_group_member FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS org_group_member_tenant_isolation ON org_group_member;
CREATE POLICY org_group_member_tenant_isolation ON org_group_member
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE org_role_permission ENABLE ROW LEVEL SECURITY;
ALTER TABLE org_role_permission FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS org_role_permission_tenant_isolation ON org_role_permission;
CREATE POLICY org_role_permission_tenant_isolation ON org_role_permission
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE org_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE org_settings FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS org_settings_tenant_isolation ON org_settings;
CREATE POLICY org_settings_tenant_isolation ON org_settings
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE organization_domain ENABLE ROW LEVEL SECURITY;
ALTER TABLE organization_domain FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS organization_domain_tenant_isolation ON organization_domain;
CREATE POLICY organization_domain_tenant_isolation ON organization_domain
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

-- organization_domain: any session reads it, and only the bound tenant writes it.
DROP POLICY IF EXISTS organization_domain_open_read ON organization_domain;
CREATE POLICY organization_domain_open_read ON organization_domain FOR SELECT USING (true);

ALTER TABLE pending_actions ENABLE ROW LEVEL SECURITY;
ALTER TABLE pending_actions FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pending_actions_tenant_isolation ON pending_actions;
CREATE POLICY pending_actions_tenant_isolation ON pending_actions
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pending_commit ENABLE ROW LEVEL SECURITY;
ALTER TABLE pending_commit FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pending_commit_tenant_isolation ON pending_commit;
CREATE POLICY pending_commit_tenant_isolation ON pending_commit
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE person ENABLE ROW LEVEL SECURITY;
ALTER TABLE person FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS person_tenant_isolation ON person;
CREATE POLICY person_tenant_isolation ON person
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE plugins ENABLE ROW LEVEL SECURITY;
ALTER TABLE plugins FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS plugins_tenant_isolation ON plugins;
CREATE POLICY plugins_tenant_isolation ON plugins
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_activities ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_activities FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_activities_tenant_isolation ON pm_activities;
CREATE POLICY pm_activities_tenant_isolation ON pm_activities
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_agent_run_activities ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_agent_run_activities FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_agent_run_activities_tenant_isolation ON pm_agent_run_activities;
CREATE POLICY pm_agent_run_activities_tenant_isolation ON pm_agent_run_activities
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_agent_run_strands ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_agent_run_strands FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_agent_run_strands_tenant_isolation ON pm_agent_run_strands;
CREATE POLICY pm_agent_run_strands_tenant_isolation ON pm_agent_run_strands
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_project_sequences ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_project_sequences FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_project_sequences_tenant_isolation ON pm_project_sequences;
CREATE POLICY pm_project_sequences_tenant_isolation ON pm_project_sequences
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_sequence_reservations ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_sequence_reservations FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_sequence_reservations_tenant_isolation ON pm_sequence_reservations;
CREATE POLICY pm_sequence_reservations_tenant_isolation ON pm_sequence_reservations
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_agent_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_agent_runs FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_agent_runs_tenant_isolation ON pm_agent_runs;
CREATE POLICY pm_agent_runs_tenant_isolation ON pm_agent_runs
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_change_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_change_log FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_change_log_tenant_isolation ON pm_change_log;
CREATE POLICY pm_change_log_tenant_isolation ON pm_change_log
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_custom_fields ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_custom_fields FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_custom_fields_tenant_isolation ON pm_custom_fields;
CREATE POLICY pm_custom_fields_tenant_isolation ON pm_custom_fields
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_intake ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_intake FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_intake_tenant_isolation ON pm_intake;
CREATE POLICY pm_intake_tenant_isolation ON pm_intake
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_member_switch_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_member_switch_runs FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_member_switch_runs_tenant_isolation ON pm_member_switch_runs;
CREATE POLICY pm_member_switch_runs_tenant_isolation ON pm_member_switch_runs
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_notifications ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_notifications FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_notifications_tenant_isolation ON pm_notifications;
CREATE POLICY pm_notifications_tenant_isolation ON pm_notifications
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_project_grants ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_project_grants FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_project_grants_tenant_isolation ON pm_project_grants;
CREATE POLICY pm_project_grants_tenant_isolation ON pm_project_grants
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_project_watchers ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_project_watchers FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_project_watchers_tenant_isolation ON pm_project_watchers;
CREATE POLICY pm_project_watchers_tenant_isolation ON pm_project_watchers
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_projects ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_projects FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_projects_tenant_isolation ON pm_projects;
CREATE POLICY pm_projects_tenant_isolation ON pm_projects
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_recurrences ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_recurrences FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_recurrences_tenant_isolation ON pm_recurrences;
CREATE POLICY pm_recurrences_tenant_isolation ON pm_recurrences
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_report_recipients ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_report_recipients FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_report_recipients_tenant_isolation ON pm_report_recipients;
CREATE POLICY pm_report_recipients_tenant_isolation ON pm_report_recipients
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_reports ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_reports FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_reports_tenant_isolation ON pm_reports;
CREATE POLICY pm_reports_tenant_isolation ON pm_reports
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_tags ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_tags FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_tags_tenant_isolation ON pm_tags;
CREATE POLICY pm_tags_tenant_isolation ON pm_tags
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_task_assignees ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_task_assignees FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_task_assignees_tenant_isolation ON pm_task_assignees;
CREATE POLICY pm_task_assignees_tenant_isolation ON pm_task_assignees
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_task_attachments ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_task_attachments FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_task_attachments_tenant_isolation ON pm_task_attachments;
CREATE POLICY pm_task_attachments_tenant_isolation ON pm_task_attachments
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_task_counters ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_task_counters FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_task_counters_tenant_isolation ON pm_task_counters;
CREATE POLICY pm_task_counters_tenant_isolation ON pm_task_counters
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_task_links ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_task_links FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_task_links_tenant_isolation ON pm_task_links;
CREATE POLICY pm_task_links_tenant_isolation ON pm_task_links
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_task_refs ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_task_refs FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_task_refs_tenant_isolation ON pm_task_refs;
CREATE POLICY pm_task_refs_tenant_isolation ON pm_task_refs
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_release_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_release_events FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_release_events_tenant_isolation ON pm_release_events;
CREATE POLICY pm_release_events_tenant_isolation ON pm_release_events
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_github_writeback ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_github_writeback FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_github_writeback_tenant_isolation ON pm_github_writeback;
CREATE POLICY pm_github_writeback_tenant_isolation ON pm_github_writeback
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_task_personal ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_task_personal FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_task_personal_tenant_isolation ON pm_task_personal;
CREATE POLICY pm_task_personal_tenant_isolation ON pm_task_personal
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_task_statuses ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_task_statuses FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_task_statuses_tenant_isolation ON pm_task_statuses;
CREATE POLICY pm_task_statuses_tenant_isolation ON pm_task_statuses
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_task_tombstones ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_task_tombstones FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_task_tombstones_tenant_isolation ON pm_task_tombstones;
CREATE POLICY pm_task_tombstones_tenant_isolation ON pm_task_tombstones
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_task_types ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_task_types FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_task_types_tenant_isolation ON pm_task_types;
CREATE POLICY pm_task_types_tenant_isolation ON pm_task_types
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_task_watchers ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_task_watchers FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_task_watchers_tenant_isolation ON pm_task_watchers;
CREATE POLICY pm_task_watchers_tenant_isolation ON pm_task_watchers
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_tasks FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_tasks_tenant_isolation ON pm_tasks;
CREATE POLICY pm_tasks_tenant_isolation ON pm_tasks
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_view_task_positions ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_view_task_positions FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_view_task_positions_tenant_isolation ON pm_view_task_positions;
CREATE POLICY pm_view_task_positions_tenant_isolation ON pm_view_task_positions
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_view_user_state ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_view_user_state FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_view_user_state_tenant_isolation ON pm_view_user_state;
CREATE POLICY pm_view_user_state_tenant_isolation ON pm_view_user_state
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_views ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_views FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_views_tenant_isolation ON pm_views;
CREATE POLICY pm_views_tenant_isolation ON pm_views
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE project ENABLE ROW LEVEL SECURITY;
ALTER TABLE project FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS project_tenant_isolation ON project;
CREATE POLICY project_tenant_isolation ON project
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE public_doors ENABLE ROW LEVEL SECURITY;
ALTER TABLE public_doors FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS public_doors_tenant_isolation ON public_doors;
CREATE POLICY public_doors_tenant_isolation ON public_doors
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_forms ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_forms FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_forms_tenant_isolation ON crm_forms;
CREATE POLICY crm_forms_tenant_isolation ON crm_forms
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_form_submissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_form_submissions FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_form_submissions_tenant_isolation ON crm_form_submissions;
CREATE POLICY crm_form_submissions_tenant_isolation ON crm_form_submissions
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_consents ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_consents FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_consents_tenant_isolation ON crm_consents;
CREATE POLICY crm_consents_tenant_isolation ON crm_consents
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_form_mails ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_form_mails FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_form_mails_tenant_isolation ON crm_form_mails;
CREATE POLICY crm_form_mails_tenant_isolation ON crm_form_mails
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_value_groups ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_value_groups FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_value_groups_tenant_isolation ON crm_value_groups;
CREATE POLICY crm_value_groups_tenant_isolation ON crm_value_groups
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_value_group_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_value_group_members FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_value_group_members_tenant_isolation ON crm_value_group_members;
CREATE POLICY crm_value_group_members_tenant_isolation ON crm_value_group_members
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_import_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_import_runs FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_import_runs_tenant_isolation ON crm_import_runs;
CREATE POLICY crm_import_runs_tenant_isolation ON crm_import_runs
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_import_rows ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_import_rows FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_import_rows_tenant_isolation ON crm_import_rows;
CREATE POLICY crm_import_rows_tenant_isolation ON crm_import_rows
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_tags ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_tags FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_tags_tenant_isolation ON crm_tags;
CREATE POLICY crm_tags_tenant_isolation ON crm_tags
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_record_tags ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_record_tags FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_record_tags_tenant_isolation ON crm_record_tags;
CREATE POLICY crm_record_tags_tenant_isolation ON crm_record_tags
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_lead_assign_rules ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_lead_assign_rules FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_lead_assign_rules_tenant_isolation ON crm_lead_assign_rules;
CREATE POLICY crm_lead_assign_rules_tenant_isolation ON crm_lead_assign_rules
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_deleted_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_deleted_records FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_deleted_records_tenant_isolation ON crm_deleted_records;
CREATE POLICY crm_deleted_records_tenant_isolation ON crm_deleted_records
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_merged_ids ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_merged_ids FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_merged_ids_tenant_isolation ON crm_merged_ids;
CREATE POLICY crm_merged_ids_tenant_isolation ON crm_merged_ids
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_targets ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_targets FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_targets_tenant_isolation ON crm_targets;
CREATE POLICY crm_targets_tenant_isolation ON crm_targets
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE summary_run ENABLE ROW LEVEL SECURITY;
ALTER TABLE summary_run FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS summary_run_tenant_isolation ON summary_run;
CREATE POLICY summary_run_tenant_isolation ON summary_run
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE task ENABLE ROW LEVEL SECURITY;
ALTER TABLE task FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS task_tenant_isolation ON task;
CREATE POLICY task_tenant_isolation ON task
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE task_accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE task_accounts FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS task_accounts_tenant_isolation ON task_accounts;
CREATE POLICY task_accounts_tenant_isolation ON task_accounts
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE transcript_segment ENABLE ROW LEVEL SECURITY;
ALTER TABLE transcript_segment FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS transcript_segment_tenant_isolation ON transcript_segment;
CREATE POLICY transcript_segment_tenant_isolation ON transcript_segment
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE user_permission_override ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_permission_override FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS user_permission_override_tenant_isolation ON user_permission_override;
CREATE POLICY user_permission_override_tenant_isolation ON user_permission_override
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE user_role ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_role FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS user_role_tenant_isolation ON user_role;
CREATE POLICY user_role_tenant_isolation ON user_role
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE wa_accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE wa_accounts FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS wa_accounts_tenant_isolation ON wa_accounts;
CREATE POLICY wa_accounts_tenant_isolation ON wa_accounts
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE wa_ai_drafts ENABLE ROW LEVEL SECURITY;
ALTER TABLE wa_ai_drafts FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS wa_ai_drafts_tenant_isolation ON wa_ai_drafts;
CREATE POLICY wa_ai_drafts_tenant_isolation ON wa_ai_drafts
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE wa_categories ENABLE ROW LEVEL SECURITY;
ALTER TABLE wa_categories FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS wa_categories_tenant_isolation ON wa_categories;
CREATE POLICY wa_categories_tenant_isolation ON wa_categories
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE wa_chat_avatars ENABLE ROW LEVEL SECURITY;
ALTER TABLE wa_chat_avatars FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS wa_chat_avatars_tenant_isolation ON wa_chat_avatars;
CREATE POLICY wa_chat_avatars_tenant_isolation ON wa_chat_avatars
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE wa_chat_labels ENABLE ROW LEVEL SECURITY;
ALTER TABLE wa_chat_labels FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS wa_chat_labels_tenant_isolation ON wa_chat_labels;
CREATE POLICY wa_chat_labels_tenant_isolation ON wa_chat_labels
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE wa_chat_status ENABLE ROW LEVEL SECURITY;
ALTER TABLE wa_chat_status FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS wa_chat_status_tenant_isolation ON wa_chat_status;
CREATE POLICY wa_chat_status_tenant_isolation ON wa_chat_status
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE wa_chats ENABLE ROW LEVEL SECURITY;
ALTER TABLE wa_chats FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS wa_chats_tenant_isolation ON wa_chats;
CREATE POLICY wa_chats_tenant_isolation ON wa_chats
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE wa_commitments ENABLE ROW LEVEL SECURITY;
ALTER TABLE wa_commitments FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS wa_commitments_tenant_isolation ON wa_commitments;
CREATE POLICY wa_commitments_tenant_isolation ON wa_commitments
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE wa_contacts ENABLE ROW LEVEL SECURITY;
ALTER TABLE wa_contacts FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS wa_contacts_tenant_isolation ON wa_contacts;
CREATE POLICY wa_contacts_tenant_isolation ON wa_contacts
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE wa_event ENABLE ROW LEVEL SECURITY;
ALTER TABLE wa_event FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS wa_event_tenant_isolation ON wa_event;
CREATE POLICY wa_event_tenant_isolation ON wa_event
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE wa_group_summaries ENABLE ROW LEVEL SECURITY;
ALTER TABLE wa_group_summaries FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS wa_group_summaries_tenant_isolation ON wa_group_summaries;
CREATE POLICY wa_group_summaries_tenant_isolation ON wa_group_summaries
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE wa_labels ENABLE ROW LEVEL SECURITY;
ALTER TABLE wa_labels FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS wa_labels_tenant_isolation ON wa_labels;
CREATE POLICY wa_labels_tenant_isolation ON wa_labels
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE wa_media ENABLE ROW LEVEL SECURITY;
ALTER TABLE wa_media FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS wa_media_tenant_isolation ON wa_media;
CREATE POLICY wa_media_tenant_isolation ON wa_media
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE wa_message_embeddings ENABLE ROW LEVEL SECURITY;
ALTER TABLE wa_message_embeddings FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS wa_message_embeddings_tenant_isolation ON wa_message_embeddings;
CREATE POLICY wa_message_embeddings_tenant_isolation ON wa_message_embeddings
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE wa_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE wa_messages FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS wa_messages_tenant_isolation ON wa_messages;
CREATE POLICY wa_messages_tenant_isolation ON wa_messages
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE wa_saved_replies ENABLE ROW LEVEL SECURITY;
ALTER TABLE wa_saved_replies FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS wa_saved_replies_tenant_isolation ON wa_saved_replies;
CREATE POLICY wa_saved_replies_tenant_isolation ON wa_saved_replies
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE wa_sync_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE wa_sync_log FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS wa_sync_log_tenant_isolation ON wa_sync_log;
CREATE POLICY wa_sync_log_tenant_isolation ON wa_sync_log
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE wa_templates ENABLE ROW LEVEL SECURITY;
ALTER TABLE wa_templates FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS wa_templates_tenant_isolation ON wa_templates;
CREATE POLICY wa_templates_tenant_isolation ON wa_templates
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE whatsapp_bot_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE whatsapp_bot_messages FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS whatsapp_bot_messages_tenant_isolation ON whatsapp_bot_messages;
CREATE POLICY whatsapp_bot_messages_tenant_isolation ON whatsapp_bot_messages
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE whatsapp_member_links ENABLE ROW LEVEL SECURITY;
ALTER TABLE whatsapp_member_links FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS whatsapp_member_links_tenant_isolation ON whatsapp_member_links;
CREATE POLICY whatsapp_member_links_tenant_isolation ON whatsapp_member_links
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE whatsapp_pending_acts ENABLE ROW LEVEL SECURITY;
ALTER TABLE whatsapp_pending_acts FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS whatsapp_pending_acts_tenant_isolation ON whatsapp_pending_acts;
CREATE POLICY whatsapp_pending_acts_tenant_isolation ON whatsapp_pending_acts
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE workflow_modules ENABLE ROW LEVEL SECURITY;
ALTER TABLE workflow_modules FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS workflow_modules_tenant_isolation ON workflow_modules;
CREATE POLICY workflow_modules_tenant_isolation ON workflow_modules
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE workflow_run_pauses ENABLE ROW LEVEL SECURITY;
ALTER TABLE workflow_run_pauses FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS workflow_run_pauses_tenant_isolation ON workflow_run_pauses;
CREATE POLICY workflow_run_pauses_tenant_isolation ON workflow_run_pauses
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE workflow_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE workflow_runs FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS workflow_runs_tenant_isolation ON workflow_runs;
CREATE POLICY workflow_runs_tenant_isolation ON workflow_runs
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE workflow_triggers ENABLE ROW LEVEL SECURITY;
ALTER TABLE workflow_triggers FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS workflow_triggers_tenant_isolation ON workflow_triggers;
CREATE POLICY workflow_triggers_tenant_isolation ON workflow_triggers
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE workflow_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE workflow_versions FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS workflow_versions_tenant_isolation ON workflow_versions;
CREATE POLICY workflow_versions_tenant_isolation ON workflow_versions
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE workflows ENABLE ROW LEVEL SECURITY;
ALTER TABLE workflows FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS workflows_tenant_isolation ON workflows;
CREATE POLICY workflows_tenant_isolation ON workflows
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE my_day_card_state ENABLE ROW LEVEL SECURITY;
ALTER TABLE my_day_card_state FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS my_day_card_state_tenant_isolation ON my_day_card_state;
CREATE POLICY my_day_card_state_tenant_isolation ON my_day_card_state
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE my_day_judgments ENABLE ROW LEVEL SECURITY;
ALTER TABLE my_day_judgments FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS my_day_judgments_tenant_isolation ON my_day_judgments;
CREATE POLICY my_day_judgments_tenant_isolation ON my_day_judgments
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE reach_outbox ENABLE ROW LEVEL SECURITY;
ALTER TABLE reach_outbox FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS reach_outbox_tenant_isolation ON reach_outbox;
CREATE POLICY reach_outbox_tenant_isolation ON reach_outbox
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE reach_signal_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE reach_signal_log FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS reach_signal_log_tenant_isolation ON reach_signal_log;
CREATE POLICY reach_signal_log_tenant_isolation ON reach_signal_log
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE artifact_member ENABLE ROW LEVEL SECURITY;
ALTER TABLE artifact_member FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS artifact_member_tenant_isolation ON artifact_member;
CREATE POLICY artifact_member_tenant_isolation ON artifact_member
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE artifact_shares ENABLE ROW LEVEL SECURITY;
ALTER TABLE artifact_shares FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS artifact_shares_tenant_isolation ON artifact_shares;
CREATE POLICY artifact_shares_tenant_isolation ON artifact_shares
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE artifacts ENABLE ROW LEVEL SECURITY;
ALTER TABLE artifacts FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS artifacts_tenant_isolation ON artifacts;
CREATE POLICY artifacts_tenant_isolation ON artifacts
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE reach_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE reach_requests FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS reach_requests_tenant_isolation ON reach_requests;
CREATE POLICY reach_requests_tenant_isolation ON reach_requests
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE kb_links ENABLE ROW LEVEL SECURITY;
ALTER TABLE kb_links FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS kb_links_tenant_isolation ON kb_links;
CREATE POLICY kb_links_tenant_isolation ON kb_links
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE kb_page_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE kb_page_versions FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS kb_page_versions_tenant_isolation ON kb_page_versions;
CREATE POLICY kb_page_versions_tenant_isolation ON kb_page_versions
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE kb_pages ENABLE ROW LEVEL SECURITY;
ALTER TABLE kb_pages FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS kb_pages_tenant_isolation ON kb_pages;
CREATE POLICY kb_pages_tenant_isolation ON kb_pages
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE kb_space_grants ENABLE ROW LEVEL SECURITY;
ALTER TABLE kb_space_grants FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS kb_space_grants_tenant_isolation ON kb_space_grants;
CREATE POLICY kb_space_grants_tenant_isolation ON kb_space_grants
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE kb_spaces ENABLE ROW LEVEL SECURITY;
ALTER TABLE kb_spaces FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS kb_spaces_tenant_isolation ON kb_spaces;
CREATE POLICY kb_spaces_tenant_isolation ON kb_spaces
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE kb_chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE kb_chunks FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS kb_chunks_tenant_isolation ON kb_chunks;
CREATE POLICY kb_chunks_tenant_isolation ON kb_chunks
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_field_fill ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_field_fill FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_field_fill_tenant_isolation ON crm_field_fill;
CREATE POLICY crm_field_fill_tenant_isolation ON crm_field_fill
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_mapping_plans ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_mapping_plans FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_mapping_plans_tenant_isolation ON crm_mapping_plans;
CREATE POLICY crm_mapping_plans_tenant_isolation ON crm_mapping_plans
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_note_labels ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_note_labels FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_note_labels_tenant_isolation ON crm_note_labels;
CREATE POLICY crm_note_labels_tenant_isolation ON crm_note_labels
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_note_vectors ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_note_vectors FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_note_vectors_tenant_isolation ON crm_note_vectors;
CREATE POLICY crm_note_vectors_tenant_isolation ON crm_note_vectors
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_digests ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_digests FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_digests_tenant_isolation ON crm_digests;
CREATE POLICY crm_digests_tenant_isolation ON crm_digests
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_business_rules ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_business_rules FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_business_rules_tenant_isolation ON crm_business_rules;
CREATE POLICY crm_business_rules_tenant_isolation ON crm_business_rules
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_draft_sends ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_draft_sends FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_draft_sends_tenant_isolation ON email_draft_sends;
CREATE POLICY email_draft_sends_tenant_isolation ON email_draft_sends
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_scheduled_sends ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_scheduled_sends FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_scheduled_sends_tenant_isolation ON email_scheduled_sends;
CREATE POLICY email_scheduled_sends_tenant_isolation ON email_scheduled_sends
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE kb_favorites ENABLE ROW LEVEL SECURITY;
ALTER TABLE kb_favorites FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS kb_favorites_tenant_isolation ON kb_favorites;
CREATE POLICY kb_favorites_tenant_isolation ON kb_favorites
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE kb_page_proposals ENABLE ROW LEVEL SECURITY;
ALTER TABLE kb_page_proposals FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS kb_page_proposals_tenant_isolation ON kb_page_proposals;
CREATE POLICY kb_page_proposals_tenant_isolation ON kb_page_proposals
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE kb_gaps ENABLE ROW LEVEL SECURITY;
ALTER TABLE kb_gaps FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS kb_gaps_tenant_isolation ON kb_gaps;
CREATE POLICY kb_gaps_tenant_isolation ON kb_gaps
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_mailbox_grants ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_mailbox_grants FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_mailbox_grants_tenant_isolation ON email_mailbox_grants;
CREATE POLICY email_mailbox_grants_tenant_isolation ON email_mailbox_grants
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_thread_assignments ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_thread_assignments FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_thread_assignments_tenant_isolation ON email_thread_assignments;
CREATE POLICY email_thread_assignments_tenant_isolation ON email_thread_assignments
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_send_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_send_log FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_send_log_tenant_isolation ON email_send_log;
CREATE POLICY email_send_log_tenant_isolation ON email_send_log
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_mailbox_member_prefs ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_mailbox_member_prefs FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_mailbox_member_prefs_tenant_isolation ON email_mailbox_member_prefs;
CREATE POLICY email_mailbox_member_prefs_tenant_isolation ON email_mailbox_member_prefs
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE kb_entities ENABLE ROW LEVEL SECURITY;
ALTER TABLE kb_entities FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS kb_entities_tenant_isolation ON kb_entities;
CREATE POLICY kb_entities_tenant_isolation ON kb_entities
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE kb_sources ENABLE ROW LEVEL SECURITY;
ALTER TABLE kb_sources FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS kb_sources_tenant_isolation ON kb_sources;
CREATE POLICY kb_sources_tenant_isolation ON kb_sources
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE kb_source_nodes ENABLE ROW LEVEL SECURITY;
ALTER TABLE kb_source_nodes FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS kb_source_nodes_tenant_isolation ON kb_source_nodes;
CREATE POLICY kb_source_nodes_tenant_isolation ON kb_source_nodes
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE push_subscriptions ENABLE ROW LEVEL SECURITY;
ALTER TABLE push_subscriptions FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS push_subscriptions_tenant_isolation ON push_subscriptions;
CREATE POLICY push_subscriptions_tenant_isolation ON push_subscriptions
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE reminders ENABLE ROW LEVEL SECURITY;
ALTER TABLE reminders FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS reminders_tenant_isolation ON reminders;
CREATE POLICY reminders_tenant_isolation ON reminders
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE reminder_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE reminder_events FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS reminder_events_tenant_isolation ON reminder_events;
CREATE POLICY reminder_events_tenant_isolation ON reminder_events
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE kb_sync_cursors ENABLE ROW LEVEL SECURITY;
ALTER TABLE kb_sync_cursors FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS kb_sync_cursors_tenant_isolation ON kb_sync_cursors;
CREATE POLICY kb_sync_cursors_tenant_isolation ON kb_sync_cursors
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE kb_sync_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE kb_sync_runs FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS kb_sync_runs_tenant_isolation ON kb_sync_runs;
CREATE POLICY kb_sync_runs_tenant_isolation ON kb_sync_runs
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE kb_node_access ENABLE ROW LEVEL SECURITY;
ALTER TABLE kb_node_access FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS kb_node_access_tenant_isolation ON kb_node_access;
CREATE POLICY kb_node_access_tenant_isolation ON kb_node_access
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE jobs FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS jobs_tenant_isolation ON jobs;
CREATE POLICY jobs_tenant_isolation ON jobs
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE unattended_incidents ENABLE ROW LEVEL SECURITY;
ALTER TABLE unattended_incidents FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS unattended_incidents_tenant_isolation ON unattended_incidents;
CREATE POLICY unattended_incidents_tenant_isolation ON unattended_incidents
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE unattended_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE unattended_runs FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS unattended_runs_tenant_isolation ON unattended_runs;
CREATE POLICY unattended_runs_tenant_isolation ON unattended_runs
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE brief_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE brief_runs FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS brief_runs_tenant_isolation ON brief_runs;
CREATE POLICY brief_runs_tenant_isolation ON brief_runs
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE brief_claims ENABLE ROW LEVEL SECURITY;
ALTER TABLE brief_claims FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS brief_claims_tenant_isolation ON brief_claims;
CREATE POLICY brief_claims_tenant_isolation ON brief_claims
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_app_assets ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_app_assets FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_app_assets_tenant_isolation ON studio_app_assets;
CREATE POLICY studio_app_assets_tenant_isolation ON studio_app_assets
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_data_backups ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_data_backups FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_data_backups_tenant_isolation ON studio_data_backups;
CREATE POLICY studio_data_backups_tenant_isolation ON studio_data_backups
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_backup_rows ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_backup_rows FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_backup_rows_tenant_isolation ON studio_backup_rows;
CREATE POLICY studio_backup_rows_tenant_isolation ON studio_backup_rows
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_backup_files ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_backup_files FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_backup_files_tenant_isolation ON studio_backup_files;
CREATE POLICY studio_backup_files_tenant_isolation ON studio_backup_files
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_migration_rows ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_migration_rows FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_migration_rows_tenant_isolation ON studio_migration_rows;
CREATE POLICY studio_migration_rows_tenant_isolation ON studio_migration_rows
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_record_vectors ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_record_vectors FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_record_vectors_tenant_isolation ON studio_record_vectors;
CREATE POLICY studio_record_vectors_tenant_isolation ON studio_record_vectors
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE seat_waiting ENABLE ROW LEVEL SECURITY;
ALTER TABLE seat_waiting FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS seat_waiting_tenant_isolation ON seat_waiting;
CREATE POLICY seat_waiting_tenant_isolation ON seat_waiting
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE usage_minute ENABLE ROW LEVEL SECURITY;
ALTER TABLE usage_minute FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS usage_minute_tenant_isolation ON usage_minute;
CREATE POLICY usage_minute_tenant_isolation ON usage_minute
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE usage_day ENABLE ROW LEVEL SECURITY;
ALTER TABLE usage_day FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS usage_day_tenant_isolation ON usage_day;
CREATE POLICY usage_day_tenant_isolation ON usage_day
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE usage_push_mark ENABLE ROW LEVEL SECURITY;
ALTER TABLE usage_push_mark FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS usage_push_mark_tenant_isolation ON usage_push_mark;
CREATE POLICY usage_push_mark_tenant_isolation ON usage_push_mark
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE usage_push_member ENABLE ROW LEVEL SECURITY;
ALTER TABLE usage_push_member FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS usage_push_member_tenant_isolation ON usage_push_member;
CREATE POLICY usage_push_member_tenant_isolation ON usage_push_member
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE usage_forget ENABLE ROW LEVEL SECURITY;
ALTER TABLE usage_forget FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS usage_forget_tenant_isolation ON usage_forget;
CREATE POLICY usage_forget_tenant_isolation ON usage_forget
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE usage_push_refused ENABLE ROW LEVEL SECURITY;
ALTER TABLE usage_push_refused FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS usage_push_refused_tenant_isolation ON usage_push_refused;
CREATE POLICY usage_push_refused_tenant_isolation ON usage_push_refused
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_skills ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_skills FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_skills_tenant_isolation ON studio_skills;
CREATE POLICY studio_skills_tenant_isolation ON studio_skills
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_skill_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_skill_versions FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_skill_versions_tenant_isolation ON studio_skill_versions;
CREATE POLICY studio_skill_versions_tenant_isolation ON studio_skill_versions
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_skill_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_skill_runs FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_skill_runs_tenant_isolation ON studio_skill_runs;
CREATE POLICY studio_skill_runs_tenant_isolation ON studio_skill_runs
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE package_install ENABLE ROW LEVEL SECURITY;
ALTER TABLE package_install FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS package_install_tenant_isolation ON package_install;
CREATE POLICY package_install_tenant_isolation ON package_install
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE package_contribution ENABLE ROW LEVEL SECURITY;
ALTER TABLE package_contribution FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS package_contribution_tenant_isolation ON package_contribution;
CREATE POLICY package_contribution_tenant_isolation ON package_contribution
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_objects ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_objects FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_objects_tenant_isolation ON studio_objects;
CREATE POLICY studio_objects_tenant_isolation ON studio_objects
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_batch_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_batch_items FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_batch_items_tenant_isolation ON studio_batch_items;
CREATE POLICY studio_batch_items_tenant_isolation ON studio_batch_items
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_batches ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_batches FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_batches_tenant_isolation ON studio_batches;
CREATE POLICY studio_batches_tenant_isolation ON studio_batches
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_saved_views ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_saved_views FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_saved_views_tenant_isolation ON studio_saved_views;
CREATE POLICY studio_saved_views_tenant_isolation ON studio_saved_views
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_object_counters ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_object_counters FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_object_counters_tenant_isolation ON studio_object_counters;
CREATE POLICY studio_object_counters_tenant_isolation ON studio_object_counters
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_mcp_tool_approvals ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_mcp_tool_approvals FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_mcp_tool_approvals_tenant_isolation ON studio_mcp_tool_approvals;
CREATE POLICY studio_mcp_tool_approvals_tenant_isolation ON studio_mcp_tool_approvals
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_record_files ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_record_files FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_record_files_tenant_isolation ON studio_record_files;
CREATE POLICY studio_record_files_tenant_isolation ON studio_record_files
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_object_fields ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_object_fields FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_object_fields_tenant_isolation ON studio_object_fields;
CREATE POLICY studio_object_fields_tenant_isolation ON studio_object_fields
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_records FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_records_tenant_isolation ON studio_records;
CREATE POLICY studio_records_tenant_isolation ON studio_records
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_record_changes ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_record_changes FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_record_changes_tenant_isolation ON studio_record_changes;
CREATE POLICY studio_record_changes_tenant_isolation ON studio_record_changes
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_record_hot ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_record_hot FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_record_hot_tenant_isolation ON studio_record_hot;
CREATE POLICY studio_record_hot_tenant_isolation ON studio_record_hot
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_org_usage ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_org_usage FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_org_usage_tenant_isolation ON studio_org_usage;
CREATE POLICY studio_org_usage_tenant_isolation ON studio_org_usage
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE goal_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE goal_records FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS goal_records_tenant_isolation ON goal_records;
CREATE POLICY goal_records_tenant_isolation ON goal_records
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_project_authorities ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_project_authorities FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_project_authorities_tenant_isolation ON pm_project_authorities;
CREATE POLICY pm_project_authorities_tenant_isolation ON pm_project_authorities
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_decisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_decisions FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_decisions_tenant_isolation ON pm_decisions;
CREATE POLICY pm_decisions_tenant_isolation ON pm_decisions
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_agent_guidance ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_agent_guidance FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_agent_guidance_tenant_isolation ON pm_agent_guidance;
CREATE POLICY pm_agent_guidance_tenant_isolation ON pm_agent_guidance
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_change_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_change_log FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_change_log_tenant_isolation ON crm_change_log;
CREATE POLICY crm_change_log_tenant_isolation ON crm_change_log
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE package_field_value ENABLE ROW LEVEL SECURITY;
ALTER TABLE package_field_value FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS package_field_value_tenant_isolation ON package_field_value;
CREATE POLICY package_field_value_tenant_isolation ON package_field_value
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_agent_policies ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_agent_policies FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_agent_policies_tenant_isolation ON pm_agent_policies;
CREATE POLICY pm_agent_policies_tenant_isolation ON pm_agent_policies
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_cycles ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_cycles FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_cycles_tenant_isolation ON pm_cycles;
CREATE POLICY pm_cycles_tenant_isolation ON pm_cycles
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_cycle_tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_cycle_tasks FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_cycle_tasks_tenant_isolation ON pm_cycle_tasks;
CREATE POLICY pm_cycle_tasks_tenant_isolation ON pm_cycle_tasks
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_cycle_committed ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_cycle_committed FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_cycle_committed_tenant_isolation ON pm_cycle_committed;
CREATE POLICY pm_cycle_committed_tenant_isolation ON pm_cycle_committed
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_cycle_capacity ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_cycle_capacity FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_cycle_capacity_tenant_isolation ON pm_cycle_capacity;
CREATE POLICY pm_cycle_capacity_tenant_isolation ON pm_cycle_capacity
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_signature_images ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_signature_images FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_signature_images_tenant_isolation ON email_signature_images;
CREATE POLICY email_signature_images_tenant_isolation ON email_signature_images
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_project_updates ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_project_updates FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_project_updates_tenant_isolation ON pm_project_updates;
CREATE POLICY pm_project_updates_tenant_isolation ON pm_project_updates
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_templates ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_templates FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_templates_tenant_isolation ON pm_templates;
CREATE POLICY pm_templates_tenant_isolation ON pm_templates
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_template_applies ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_template_applies FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_template_applies_tenant_isolation ON pm_template_applies;
CREATE POLICY pm_template_applies_tenant_isolation ON pm_template_applies
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_plan_applies ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_plan_applies FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_plan_applies_tenant_isolation ON pm_plan_applies;
CREATE POLICY pm_plan_applies_tenant_isolation ON pm_plan_applies
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_agent_run_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_agent_run_log FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_agent_run_log_tenant_isolation ON pm_agent_run_log;
CREATE POLICY pm_agent_run_log_tenant_isolation ON pm_agent_run_log
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_lead_pipeline_stages ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_lead_pipeline_stages FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_lead_pipeline_stages_tenant_isolation ON crm_lead_pipeline_stages;
CREATE POLICY crm_lead_pipeline_stages_tenant_isolation ON crm_lead_pipeline_stages
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE email_signature_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_signature_settings FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_signature_settings_tenant_isolation ON email_signature_settings;
CREATE POLICY email_signature_settings_tenant_isolation ON email_signature_settings
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_epic_contracts ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_epic_contracts FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_epic_contracts_tenant_isolation ON pm_epic_contracts;
CREATE POLICY pm_epic_contracts_tenant_isolation ON pm_epic_contracts
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE failure_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE failure_events FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS failure_events_tenant_isolation ON failure_events;
CREATE POLICY failure_events_tenant_isolation ON failure_events
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE failure_org_days ENABLE ROW LEVEL SECURITY;
ALTER TABLE failure_org_days FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS failure_org_days_tenant_isolation ON failure_org_days;
CREATE POLICY failure_org_days_tenant_isolation ON failure_org_days
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE focus_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE focus_sessions FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS focus_sessions_tenant_isolation ON focus_sessions;
CREATE POLICY focus_sessions_tenant_isolation ON focus_sessions
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE tool_gaps ENABLE ROW LEVEL SECURITY;
ALTER TABLE tool_gaps FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tool_gaps_tenant_isolation ON tool_gaps;
CREATE POLICY tool_gaps_tenant_isolation ON tool_gaps
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE user_tool_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_tool_runs FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS user_tool_runs_tenant_isolation ON user_tool_runs;
CREATE POLICY user_tool_runs_tenant_isolation ON user_tool_runs
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE member_action ENABLE ROW LEVEL SECURITY;
ALTER TABLE member_action FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS member_action_tenant_isolation ON member_action;
CREATE POLICY member_action_tenant_isolation ON member_action
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE kb_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE kb_documents FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS kb_documents_tenant_isolation ON kb_documents;
CREATE POLICY kb_documents_tenant_isolation ON kb_documents
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE kb_source_includes ENABLE ROW LEVEL SECURITY;
ALTER TABLE kb_source_includes FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS kb_source_includes_tenant_isolation ON kb_source_includes;
CREATE POLICY kb_source_includes_tenant_isolation ON kb_source_includes
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE agent_box_health ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_box_health FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS agent_box_health_tenant_isolation ON agent_box_health;
CREATE POLICY agent_box_health_tenant_isolation ON agent_box_health
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_task_vectors ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_task_vectors FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_task_vectors_tenant_isolation ON pm_task_vectors;
CREATE POLICY pm_task_vectors_tenant_isolation ON pm_task_vectors
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_alignment_findings ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_alignment_findings FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_alignment_findings_tenant_isolation ON pm_alignment_findings;
CREATE POLICY pm_alignment_findings_tenant_isolation ON pm_alignment_findings
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_agent_dispatches ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_agent_dispatches FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_agent_dispatches_tenant_isolation ON pm_agent_dispatches;
CREATE POLICY pm_agent_dispatches_tenant_isolation ON pm_agent_dispatches
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_agent_dispatch_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_agent_dispatch_runs FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_agent_dispatch_runs_tenant_isolation ON pm_agent_dispatch_runs;
CREATE POLICY pm_agent_dispatch_runs_tenant_isolation ON pm_agent_dispatch_runs
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_answer_stand_ins ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_answer_stand_ins FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_answer_stand_ins_tenant_isolation ON pm_answer_stand_ins;
CREATE POLICY pm_answer_stand_ins_tenant_isolation ON pm_answer_stand_ins
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_agent_run_notices ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_agent_run_notices FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_agent_run_notices_tenant_isolation ON pm_agent_run_notices;
CREATE POLICY pm_agent_run_notices_tenant_isolation ON pm_agent_run_notices
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_agent_run_starts ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_agent_run_starts FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_agent_run_starts_tenant_isolation ON pm_agent_run_starts;
CREATE POLICY pm_agent_run_starts_tenant_isolation ON pm_agent_run_starts
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE pm_agent_run_seen ENABLE ROW LEVEL SECURITY;
ALTER TABLE pm_agent_run_seen FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS pm_agent_run_seen_tenant_isolation ON pm_agent_run_seen;
CREATE POLICY pm_agent_run_seen_tenant_isolation ON pm_agent_run_seen
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_draft_revisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_draft_revisions FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_draft_revisions_tenant_isolation ON studio_draft_revisions;
CREATE POLICY studio_draft_revisions_tenant_isolation ON studio_draft_revisions
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_org_account_approvals ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_org_account_approvals FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_org_account_approvals_tenant_isolation ON studio_org_account_approvals;
CREATE POLICY studio_org_account_approvals_tenant_isolation ON studio_org_account_approvals
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_code_lists ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_code_lists FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_code_lists_tenant_isolation ON studio_code_lists;
CREATE POLICY studio_code_lists_tenant_isolation ON studio_code_lists
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_codes ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_codes FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_codes_tenant_isolation ON studio_codes;
CREATE POLICY studio_codes_tenant_isolation ON studio_codes
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_code_favourites ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_code_favourites FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_code_favourites_tenant_isolation ON studio_code_favourites;
CREATE POLICY studio_code_favourites_tenant_isolation ON studio_code_favourites
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE team_channel_answers ENABLE ROW LEVEL SECURITY;
ALTER TABLE team_channel_answers FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS team_channel_answers_tenant_isolation ON team_channel_answers;
CREATE POLICY team_channel_answers_tenant_isolation ON team_channel_answers
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE team_channel_tags ENABLE ROW LEVEL SECURITY;
ALTER TABLE team_channel_tags FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS team_channel_tags_tenant_isolation ON team_channel_tags;
CREATE POLICY team_channel_tags_tenant_isolation ON team_channel_tags
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE team_channels ENABLE ROW LEVEL SECURITY;
ALTER TABLE team_channels FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS team_channels_tenant_isolation ON team_channels;
CREATE POLICY team_channels_tenant_isolation ON team_channels
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE team_channel_participants ENABLE ROW LEVEL SECURITY;
ALTER TABLE team_channel_participants FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS team_channel_participants_tenant_isolation ON team_channel_participants;
CREATE POLICY team_channel_participants_tenant_isolation ON team_channel_participants
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE team_channel_policies ENABLE ROW LEVEL SECURITY;
ALTER TABLE team_channel_policies FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS team_channel_policies_tenant_isolation ON team_channel_policies;
CREATE POLICY team_channel_policies_tenant_isolation ON team_channel_policies
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE studio_package_logos ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio_package_logos FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS studio_package_logos_tenant_isolation ON studio_package_logos;
CREATE POLICY studio_package_logos_tenant_isolation ON studio_package_logos
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE team_channel_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE team_channel_messages FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS team_channel_messages_tenant_isolation ON team_channel_messages;
CREATE POLICY team_channel_messages_tenant_isolation ON team_channel_messages
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE team_channel_readers ENABLE ROW LEVEL SECURITY;
ALTER TABLE team_channel_readers FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS team_channel_readers_tenant_isolation ON team_channel_readers;
CREATE POLICY team_channel_readers_tenant_isolation ON team_channel_readers
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE team_channel_imports ENABLE ROW LEVEL SECURITY;
ALTER TABLE team_channel_imports FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS team_channel_imports_tenant_isolation ON team_channel_imports;
CREATE POLICY team_channel_imports_tenant_isolation ON team_channel_imports
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE team_channel_acts ENABLE ROW LEVEL SECURITY;
ALTER TABLE team_channel_acts FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS team_channel_acts_tenant_isolation ON team_channel_acts;
CREATE POLICY team_channel_acts_tenant_isolation ON team_channel_acts
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE team_channel_posts ENABLE ROW LEVEL SECURITY;
ALTER TABLE team_channel_posts FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS team_channel_posts_tenant_isolation ON team_channel_posts;
CREATE POLICY team_channel_posts_tenant_isolation ON team_channel_posts
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE workflow_channel_post_levels ENABLE ROW LEVEL SECURITY;
ALTER TABLE workflow_channel_post_levels FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS workflow_channel_post_levels_tenant_isolation ON workflow_channel_post_levels;
CREATE POLICY workflow_channel_post_levels_tenant_isolation ON workflow_channel_post_levels
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE workflow_http_hosts ENABLE ROW LEVEL SECURITY;
ALTER TABLE workflow_http_hosts FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS workflow_http_hosts_tenant_isolation ON workflow_http_hosts;
CREATE POLICY workflow_http_hosts_tenant_isolation ON workflow_http_hosts
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE team_channel_insights ENABLE ROW LEVEL SECURITY;
ALTER TABLE team_channel_insights FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS team_channel_insights_tenant_isolation ON team_channel_insights;
CREATE POLICY team_channel_insights_tenant_isolation ON team_channel_insights
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE team_channel_insight_marks ENABLE ROW LEVEL SECURITY;
ALTER TABLE team_channel_insight_marks FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS team_channel_insight_marks_tenant_isolation ON team_channel_insight_marks;
CREATE POLICY team_channel_insight_marks_tenant_isolation ON team_channel_insight_marks
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE team_channel_file_drops ENABLE ROW LEVEL SECURITY;
ALTER TABLE team_channel_file_drops FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS team_channel_file_drops_tenant_isolation ON team_channel_file_drops;
CREATE POLICY team_channel_file_drops_tenant_isolation ON team_channel_file_drops
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE team_channel_files ENABLE ROW LEVEL SECURITY;
ALTER TABLE team_channel_files FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS team_channel_files_tenant_isolation ON team_channel_files;
CREATE POLICY team_channel_files_tenant_isolation ON team_channel_files
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE team_channel_forgotten_senders ENABLE ROW LEVEL SECURITY;
ALTER TABLE team_channel_forgotten_senders FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS team_channel_forgotten_senders_tenant_isolation ON team_channel_forgotten_senders;
CREATE POLICY team_channel_forgotten_senders_tenant_isolation ON team_channel_forgotten_senders
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE team_chat_member_matches ENABLE ROW LEVEL SECURITY;
ALTER TABLE team_chat_member_matches FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS team_chat_member_matches_tenant_isolation ON team_chat_member_matches;
CREATE POLICY team_chat_member_matches_tenant_isolation ON team_chat_member_matches
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE team_chat_wa_devices ENABLE ROW LEVEL SECURITY;
ALTER TABLE team_chat_wa_devices FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS team_chat_wa_devices_tenant_isolation ON team_chat_wa_devices;
CREATE POLICY team_chat_wa_devices_tenant_isolation ON team_chat_wa_devices
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE team_chat_wa_links ENABLE ROW LEVEL SECURITY;
ALTER TABLE team_chat_wa_links FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS team_chat_wa_links_tenant_isolation ON team_chat_wa_links;
CREATE POLICY team_chat_wa_links_tenant_isolation ON team_chat_wa_links
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE team_channel_gaps ENABLE ROW LEVEL SECURITY;
ALTER TABLE team_channel_gaps FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS team_channel_gaps_tenant_isolation ON team_channel_gaps;
CREATE POLICY team_channel_gaps_tenant_isolation ON team_channel_gaps
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_form_pictures ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_form_pictures FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_form_pictures_tenant_isolation ON crm_form_pictures;
CREATE POLICY crm_form_pictures_tenant_isolation ON crm_form_pictures
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_form_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_form_versions FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_form_versions_tenant_isolation ON crm_form_versions;
CREATE POLICY crm_form_versions_tenant_isolation ON crm_form_versions
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_quotes ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_quotes FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_quotes_tenant_isolation ON crm_quotes;
CREATE POLICY crm_quotes_tenant_isolation ON crm_quotes
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_quote_lines ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_quote_lines FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_quote_lines_tenant_isolation ON crm_quote_lines;
CREATE POLICY crm_quote_lines_tenant_isolation ON crm_quote_lines
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE crm_quote_numbers ENABLE ROW LEVEL SECURITY;
ALTER TABLE crm_quote_numbers FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS crm_quote_numbers_tenant_isolation ON crm_quote_numbers;
CREATE POLICY crm_quote_numbers_tenant_isolation ON crm_quote_numbers
    USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
