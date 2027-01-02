-- ============================================================================
-- MT-1b · phase 3/4 constraints — GENERATED, DO NOT EDIT BY HAND
-- ============================================================================
-- Regenerate with: uv run python scripts/gen_tenant_migration.py
-- Spec: project-docs/specs/saas_multitenancy.md §1.3 · MT-1b · WS-29 · D15
--
-- SET NOT NULL + FK + index. ⚠️ THIS IS THE ACCESS EXCLUSIVE PHASE — it scans each table. Apply in a window, table by table if necessary, and never behind a long-running transaction (see the generator docstring: that is the exact shape of the 14h44m outage).
--
-- Tables in this phase: 209
--
-- ⚠️ NOT a numbered migration. `apply_migrations.sh` does not replay this
-- directory. Promoting it is a deliberate act taken against a database in a
-- maintenance window — see the module docstring of the generator for the
-- outage that makes that non-negotiable.
-- ============================================================================


-- access_request
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM access_request WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: access_request still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE access_request ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE access_request ADD CONSTRAINT access_request_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS access_request_org_idx ON access_request (organization_id);

-- action_item
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM action_item WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: action_item still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE action_item ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE action_item ADD CONSTRAINT action_item_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS action_item_org_idx ON action_item (organization_id);

-- agent_avatars
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM agent_avatars WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: agent_avatars still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE agent_avatars ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE agent_avatars ADD CONSTRAINT agent_avatars_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS agent_avatars_org_idx ON agent_avatars (organization_id);

-- agent_blob
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM agent_blob WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: agent_blob still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE agent_blob ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE agent_blob ADD CONSTRAINT agent_blob_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS agent_blob_org_idx ON agent_blob (organization_id);

-- agent_connection
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM agent_connection WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: agent_connection still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE agent_connection ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE agent_connection ADD CONSTRAINT agent_connection_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS agent_connection_org_idx ON agent_connection (organization_id);

-- agent_file_history
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM agent_file_history WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: agent_file_history still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE agent_file_history ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE agent_file_history ADD CONSTRAINT agent_file_history_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS agent_file_history_org_idx ON agent_file_history (organization_id);

-- agent_run
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM agent_run WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: agent_run still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE agent_run ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE agent_run ADD CONSTRAINT agent_run_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS agent_run_org_idx ON agent_run (organization_id);

-- agent_skill_setting
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM agent_skill_setting WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: agent_skill_setting still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE agent_skill_setting ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE agent_skill_setting ADD CONSTRAINT agent_skill_setting_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS agent_skill_setting_org_idx ON agent_skill_setting (organization_id);

-- api_org_templates
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM api_org_templates WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: api_org_templates still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE api_org_templates ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE api_org_templates ADD CONSTRAINT api_org_templates_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS api_org_templates_org_idx ON api_org_templates (organization_id);

-- app_audit
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM app_audit WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: app_audit still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE app_audit ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE app_audit ADD CONSTRAINT app_audit_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS app_audit_org_idx ON app_audit (organization_id);

-- app_data
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM app_data WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: app_data still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE app_data ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE app_data ADD CONSTRAINT app_data_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS app_data_org_idx ON app_data (organization_id);

-- app_files
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM app_files WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: app_files still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE app_files ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE app_files ADD CONSTRAINT app_files_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS app_files_org_idx ON app_files (organization_id);

-- app_grants
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM app_grants WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: app_grants still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE app_grants ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE app_grants ADD CONSTRAINT app_grants_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS app_grants_org_idx ON app_grants (organization_id);

-- app_pins
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM app_pins WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: app_pins still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE app_pins ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE app_pins ADD CONSTRAINT app_pins_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS app_pins_org_idx ON app_pins (organization_id);

-- app_tool_grants
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM app_tool_grants WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: app_tool_grants still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE app_tool_grants ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE app_tool_grants ADD CONSTRAINT app_tool_grants_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS app_tool_grants_org_idx ON app_tool_grants (organization_id);

-- app_user
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM app_user WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: app_user still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE app_user ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE app_user ADD CONSTRAINT app_user_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS app_user_org_idx ON app_user (organization_id);

-- app_versions
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM app_versions WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: app_versions still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE app_versions ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE app_versions ADD CONSTRAINT app_versions_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS app_versions_org_idx ON app_versions (organization_id);

-- apps
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM apps WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: apps still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE apps ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE apps ADD CONSTRAINT apps_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS apps_org_idx ON apps (organization_id);

-- audit_event
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM audit_event WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: audit_event still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE audit_event ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE audit_event ADD CONSTRAINT audit_event_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS audit_event_org_idx ON audit_event (organization_id);

-- calendar_entries
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM calendar_entries WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: calendar_entries still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE calendar_entries ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE calendar_entries ADD CONSTRAINT calendar_entries_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS calendar_entries_org_idx ON calendar_entries (organization_id);

-- calendar_entry_attendees
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM calendar_entry_attendees WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: calendar_entry_attendees still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE calendar_entry_attendees ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE calendar_entry_attendees ADD CONSTRAINT calendar_entry_attendees_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS calendar_entry_attendees_org_idx ON calendar_entry_attendees (organization_id);

-- calendar_task_links
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM calendar_task_links WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: calendar_task_links still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE calendar_task_links ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE calendar_task_links ADD CONSTRAINT calendar_task_links_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS calendar_task_links_org_idx ON calendar_task_links (organization_id);

-- chat_card_record
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM chat_card_record WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: chat_card_record still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE chat_card_record ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE chat_card_record ADD CONSTRAINT chat_card_record_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS chat_card_record_org_idx ON chat_card_record (organization_id);

-- chat_join_log
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM chat_join_log WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: chat_join_log still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE chat_join_log ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE chat_join_log ADD CONSTRAINT chat_join_log_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS chat_join_log_org_idx ON chat_join_log (organization_id);

-- chat_message
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM chat_message WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: chat_message still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE chat_message ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE chat_message ADD CONSTRAINT chat_message_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS chat_message_org_idx ON chat_message (organization_id);

-- chat_pending_ask
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM chat_pending_ask WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: chat_pending_ask still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE chat_pending_ask ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE chat_pending_ask ADD CONSTRAINT chat_pending_ask_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS chat_pending_ask_org_idx ON chat_pending_ask (organization_id);

-- chat_session
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM chat_session WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: chat_session still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE chat_session ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE chat_session ADD CONSTRAINT chat_session_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS chat_session_org_idx ON chat_session (organization_id);

-- chat_session_agent
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM chat_session_agent WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: chat_session_agent still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE chat_session_agent ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE chat_session_agent ADD CONSTRAINT chat_session_agent_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS chat_session_agent_org_idx ON chat_session_agent (organization_id);

-- chat_session_member
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM chat_session_member WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: chat_session_member still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE chat_session_member ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE chat_session_member ADD CONSTRAINT chat_session_member_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS chat_session_member_org_idx ON chat_session_member (organization_id);

-- chat_session_participant
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM chat_session_participant WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: chat_session_participant still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE chat_session_participant ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE chat_session_participant ADD CONSTRAINT chat_session_participant_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS chat_session_participant_org_idx ON chat_session_participant (organization_id);

-- chat_topic
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM chat_topic WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: chat_topic still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE chat_topic ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE chat_topic ADD CONSTRAINT chat_topic_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS chat_topic_org_idx ON chat_topic (organization_id);

-- connection_semantic_models
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM connection_semantic_models WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: connection_semantic_models still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE connection_semantic_models ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE connection_semantic_models ADD CONSTRAINT connection_semantic_models_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS connection_semantic_models_org_idx ON connection_semantic_models (organization_id);

-- copilot_config
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM copilot_config WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: copilot_config still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE copilot_config ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE copilot_config ADD CONSTRAINT copilot_config_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS copilot_config_org_idx ON copilot_config (organization_id);

-- copilot_event
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM copilot_event WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: copilot_event still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE copilot_event ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE copilot_event ADD CONSTRAINT copilot_event_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS copilot_event_org_idx ON copilot_event (organization_id);

-- crm_activities
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_activities WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_activities still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_activities ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_activities ADD CONSTRAINT crm_activities_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_activities_org_idx ON crm_activities (organization_id);

-- crm_auto_lead_cursors
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_auto_lead_cursors WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_auto_lead_cursors still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_auto_lead_cursors ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_auto_lead_cursors ADD CONSTRAINT crm_auto_lead_cursors_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_auto_lead_cursors_org_idx ON crm_auto_lead_cursors (organization_id);

-- crm_contacts
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_contacts WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_contacts still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_contacts ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_contacts ADD CONSTRAINT crm_contacts_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_contacts_org_idx ON crm_contacts (organization_id);

-- crm_deal_contacts
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_deal_contacts WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_deal_contacts still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_deal_contacts ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_deal_contacts ADD CONSTRAINT crm_deal_contacts_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_deal_contacts_org_idx ON crm_deal_contacts (organization_id);

-- crm_deal_statuses
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_deal_statuses WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_deal_statuses still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_deal_statuses ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_deal_statuses ADD CONSTRAINT crm_deal_statuses_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_deal_statuses_org_idx ON crm_deal_statuses (organization_id);

-- crm_deals
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_deals WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_deals still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_deals ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_deals ADD CONSTRAINT crm_deals_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_deals_org_idx ON crm_deals (organization_id);

-- crm_field_defs
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_field_defs WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_field_defs still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_field_defs ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_field_defs ADD CONSTRAINT crm_field_defs_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_field_defs_org_idx ON crm_field_defs (organization_id);

-- crm_lead_statuses
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_lead_statuses WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_lead_statuses still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_lead_statuses ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_lead_statuses ADD CONSTRAINT crm_lead_statuses_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_lead_statuses_org_idx ON crm_lead_statuses (organization_id);

-- crm_leads
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_leads WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_leads still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_leads ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_leads ADD CONSTRAINT crm_leads_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_leads_org_idx ON crm_leads (organization_id);

-- crm_lost_reasons
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_lost_reasons WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_lost_reasons still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_lost_reasons ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_lost_reasons ADD CONSTRAINT crm_lost_reasons_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_lost_reasons_org_idx ON crm_lost_reasons (organization_id);

-- crm_companies
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_companies WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_companies still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_companies ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_companies ADD CONSTRAINT crm_organizations_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_organizations_org_idx ON crm_companies (organization_id);

-- crm_settings
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_settings WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_settings still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_settings ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_settings ADD CONSTRAINT crm_settings_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_settings_org_idx ON crm_settings (organization_id);

-- crm_status_changes
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_status_changes WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_status_changes still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_status_changes ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_status_changes ADD CONSTRAINT crm_status_changes_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_status_changes_org_idx ON crm_status_changes (organization_id);

-- crm_sync_cursors
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_sync_cursors WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_sync_cursors still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_sync_cursors ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_sync_cursors ADD CONSTRAINT crm_sync_cursors_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_sync_cursors_org_idx ON crm_sync_cursors (organization_id);

-- crm_sync_runs
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_sync_runs WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_sync_runs still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_sync_runs ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_sync_runs ADD CONSTRAINT crm_sync_runs_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_sync_runs_org_idx ON crm_sync_runs (organization_id);

-- crm_pipeline_stages
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_pipeline_stages WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_pipeline_stages still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_pipeline_stages ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_pipeline_stages ADD CONSTRAINT crm_pipeline_stages_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_pipeline_stages_org_idx ON crm_pipeline_stages (organization_id);

-- crm_pipelines
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_pipelines WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_pipelines still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_pipelines ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_pipelines ADD CONSTRAINT crm_pipelines_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_pipelines_org_idx ON crm_pipelines (organization_id);

-- crm_source_profiles
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_source_profiles WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_source_profiles still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_source_profiles ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_source_profiles ADD CONSTRAINT crm_source_profiles_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_source_profiles_org_idx ON crm_source_profiles (organization_id);

-- crm_views
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_views WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_views still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_views ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_views ADD CONSTRAINT crm_views_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_views_org_idx ON crm_views (organization_id);

-- crm_module_records
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_module_records WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_module_records still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_module_records ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_module_records ADD CONSTRAINT crm_module_records_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_module_records_org_idx ON crm_module_records (organization_id);

-- crm_field_rules
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_field_rules WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_field_rules still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_field_rules ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_field_rules ADD CONSTRAINT crm_field_rules_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_field_rules_org_idx ON crm_field_rules (organization_id);

-- crm_field_sections
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_field_sections WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_field_sections still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_field_sections ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_field_sections ADD CONSTRAINT crm_field_sections_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_field_sections_org_idx ON crm_field_sections (organization_id);

-- crm_convert_mappings
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_convert_mappings WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_convert_mappings still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_convert_mappings ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_convert_mappings ADD CONSTRAINT crm_convert_mappings_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_convert_mappings_org_idx ON crm_convert_mappings (organization_id);

-- crm_zoho_tombstones
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_zoho_tombstones WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_zoho_tombstones still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_zoho_tombstones ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_zoho_tombstones ADD CONSTRAINT crm_zoho_tombstones_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_zoho_tombstones_org_idx ON crm_zoho_tombstones (organization_id);

-- custom_api_definitions
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM custom_api_definitions WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: custom_api_definitions still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE custom_api_definitions ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE custom_api_definitions ADD CONSTRAINT custom_api_definitions_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS custom_api_definitions_org_idx ON custom_api_definitions (organization_id);

-- customer
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM customer WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: customer still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE customer ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE customer ADD CONSTRAINT customer_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS customer_org_idx ON customer (organization_id);

-- deal
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM deal WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: deal still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE deal ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE deal ADD CONSTRAINT deal_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS deal_org_idx ON deal (organization_id);

-- dynamic_agents
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM dynamic_agents WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: dynamic_agents still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE dynamic_agents ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE dynamic_agents ADD CONSTRAINT dynamic_agents_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS dynamic_agents_org_idx ON dynamic_agents (organization_id);

-- email_accounts
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_accounts WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_accounts still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_accounts ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_accounts ADD CONSTRAINT email_accounts_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_accounts_org_idx ON email_accounts (organization_id);

-- email_actions
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_actions WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_actions still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_actions ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_actions ADD CONSTRAINT email_actions_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_actions_org_idx ON email_actions (organization_id);

-- email_ai_drafts
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_ai_drafts WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_ai_drafts still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_ai_drafts ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_ai_drafts ADD CONSTRAINT email_ai_drafts_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_ai_drafts_org_idx ON email_ai_drafts (organization_id);

-- email_assistant_settings
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_assistant_settings WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_assistant_settings still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_assistant_settings ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_assistant_settings ADD CONSTRAINT email_assistant_settings_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_assistant_settings_org_idx ON email_assistant_settings (organization_id);

-- email_attachment_texts
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_attachment_texts WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_attachment_texts still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_attachment_texts ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_attachment_texts ADD CONSTRAINT email_attachment_texts_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_attachment_texts_org_idx ON email_attachment_texts (organization_id);

-- email_attachments
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_attachments WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_attachments still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_attachments ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_attachments ADD CONSTRAINT email_attachments_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_attachments_org_idx ON email_attachments (organization_id);

-- email_cold_senders
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_cold_senders WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_cold_senders still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_cold_senders ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_cold_senders ADD CONSTRAINT email_cold_senders_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_cold_senders_org_idx ON email_cold_senders (organization_id);

-- email_contacts
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_contacts WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_contacts still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_contacts ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_contacts ADD CONSTRAINT email_contacts_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_contacts_org_idx ON email_contacts (organization_id);

-- email_embedding_bits
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_embedding_bits WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_embedding_bits still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_embedding_bits ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_embedding_bits ADD CONSTRAINT email_embedding_bits_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_embedding_bits_org_idx ON email_embedding_bits (organization_id);

-- email_embeddings
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_embeddings WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_embeddings still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_embeddings ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_embeddings ADD CONSTRAINT email_embeddings_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_embeddings_org_idx ON email_embeddings (organization_id);

-- email_executed_rules
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_executed_rules WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_executed_rules still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_executed_rules ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_executed_rules ADD CONSTRAINT email_executed_rules_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_executed_rules_org_idx ON email_executed_rules (organization_id);

-- email_folders
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_folders WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_folders still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_folders ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_folders ADD CONSTRAINT email_folders_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_folders_org_idx ON email_folders (organization_id);

-- email_insights
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_insights WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_insights still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_insights ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_insights ADD CONSTRAINT email_insights_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_insights_org_idx ON email_insights (organization_id);

-- email_knowledge
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_knowledge WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_knowledge still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_knowledge ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_knowledge ADD CONSTRAINT email_knowledge_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_knowledge_org_idx ON email_knowledge (organization_id);

-- email_learned_patterns
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_learned_patterns WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_learned_patterns still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_learned_patterns ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_learned_patterns ADD CONSTRAINT email_learned_patterns_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_learned_patterns_org_idx ON email_learned_patterns (organization_id);

-- email_mailbox_purges
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_mailbox_purges WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_mailbox_purges still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_mailbox_purges ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_mailbox_purges ADD CONSTRAINT email_mailbox_purges_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_mailbox_purges_org_idx ON email_mailbox_purges (organization_id);

-- email_messages
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_messages WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_messages still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_messages ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_messages ADD CONSTRAINT email_messages_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_messages_org_idx ON email_messages (organization_id);

-- email_newsletters
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_newsletters WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_newsletters still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_newsletters ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_newsletters ADD CONSTRAINT email_newsletters_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_newsletters_org_idx ON email_newsletters (organization_id);

-- email_rule_guidance
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_rule_guidance WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_rule_guidance still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_rule_guidance ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_rule_guidance ADD CONSTRAINT email_rule_guidance_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_rule_guidance_org_idx ON email_rule_guidance (organization_id);

-- email_rule_patterns
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_rule_patterns WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_rule_patterns still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_rule_patterns ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_rule_patterns ADD CONSTRAINT email_rule_patterns_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_rule_patterns_org_idx ON email_rule_patterns (organization_id);

-- email_rules
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_rules WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_rules still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_rules ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_rules ADD CONSTRAINT email_rules_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_rules_org_idx ON email_rules (organization_id);

-- email_senders
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_senders WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_senders still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_senders ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_senders ADD CONSTRAINT email_senders_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_senders_org_idx ON email_senders (organization_id);

-- email_sync_log
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_sync_log WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_sync_log still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_sync_log ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_sync_log ADD CONSTRAINT email_sync_log_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_sync_log_org_idx ON email_sync_log (organization_id);

-- email_thread_counterparts
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_thread_counterparts WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_thread_counterparts still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_thread_counterparts ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_thread_counterparts ADD CONSTRAINT email_thread_counterparts_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_thread_counterparts_org_idx ON email_thread_counterparts (organization_id);

-- email_thread_status
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_thread_status WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_thread_status still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_thread_status ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_thread_status ADD CONSTRAINT email_thread_status_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_thread_status_org_idx ON email_thread_status (organization_id);

-- email_voice_profiles
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_voice_profiles WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_voice_profiles still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_voice_profiles ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_voice_profiles ADD CONSTRAINT email_voice_profiles_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_voice_profiles_org_idx ON email_voice_profiles (organization_id);

-- attachments
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM attachments WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: attachments still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE attachments ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE attachments ADD CONSTRAINT gtd_attachments_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS gtd_attachments_org_idx ON attachments (organization_id);

-- calendar_day_state
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM calendar_day_state WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: calendar_day_state still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE calendar_day_state ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE calendar_day_state ADD CONSTRAINT gtd_day_state_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS gtd_day_state_org_idx ON calendar_day_state (organization_id);

-- my_tasks_horizons
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM my_tasks_horizons WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: my_tasks_horizons still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE my_tasks_horizons ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE my_tasks_horizons ADD CONSTRAINT gtd_horizons_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS gtd_horizons_org_idx ON my_tasks_horizons (organization_id);

-- people
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM people WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: people still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE people ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE people ADD CONSTRAINT gtd_people_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS gtd_people_org_idx ON people (organization_id);

-- people_absences
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM people_absences WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: people_absences still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE people_absences ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE people_absences ADD CONSTRAINT gtd_person_absences_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS gtd_person_absences_org_idx ON people_absences (organization_id);

-- people_credentials
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM people_credentials WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: people_credentials still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE people_credentials ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE people_credentials ADD CONSTRAINT gtd_person_credentials_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS gtd_person_credentials_org_idx ON people_credentials (organization_id);

-- people_resumes
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM people_resumes WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: people_resumes still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE people_resumes ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE people_resumes ADD CONSTRAINT gtd_person_resumes_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS gtd_person_resumes_org_idx ON people_resumes (organization_id);

-- people_skills
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM people_skills WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: people_skills still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE people_skills ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE people_skills ADD CONSTRAINT gtd_person_skills_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS gtd_person_skills_org_idx ON people_skills (organization_id);

-- my_tasks_reviews
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM my_tasks_reviews WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: my_tasks_reviews still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE my_tasks_reviews ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE my_tasks_reviews ADD CONSTRAINT gtd_reviews_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS gtd_reviews_org_idx ON my_tasks_reviews (organization_id);

-- calendar_rollover_log
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM calendar_rollover_log WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: calendar_rollover_log still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE calendar_rollover_log ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE calendar_rollover_log ADD CONSTRAINT gtd_rollover_log_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS gtd_rollover_log_org_idx ON calendar_rollover_log (organization_id);

-- pm_github_issues
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_github_issues WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_github_issues still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_github_issues ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_github_issues ADD CONSTRAINT pm_github_issues_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_github_issues_org_idx ON pm_github_issues (organization_id);

-- pm_github_repos
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_github_repos WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_github_repos still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_github_repos ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_github_repos ADD CONSTRAINT pm_github_repos_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_github_repos_org_idx ON pm_github_repos (organization_id);

-- pm_import_runs
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_import_runs WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_import_runs still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_import_runs ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_import_runs ADD CONSTRAINT pm_import_runs_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_import_runs_org_idx ON pm_import_runs (organization_id);

-- maf_agent_session
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM maf_agent_session WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: maf_agent_session still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE maf_agent_session ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE maf_agent_session ADD CONSTRAINT maf_agent_session_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS maf_agent_session_org_idx ON maf_agent_session (organization_id);

-- user_settings
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM user_settings WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: user_settings still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE user_settings ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE user_settings ADD CONSTRAINT gtd_settings_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS gtd_settings_org_idx ON user_settings (organization_id);

-- integration_attention
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM integration_attention WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: integration_attention still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE integration_attention ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE integration_attention ADD CONSTRAINT integration_attention_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS integration_attention_org_idx ON integration_attention (organization_id);

-- integration_connections
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM integration_connections WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: integration_connections still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE integration_connections ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE integration_connections ADD CONSTRAINT integration_connections_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS integration_connections_org_idx ON integration_connections (organization_id);

-- live_session
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM live_session WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: live_session still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE live_session ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE live_session ADD CONSTRAINT live_session_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS live_session_org_idx ON live_session (organization_id);

-- meeting
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM meeting WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: meeting still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE meeting ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE meeting ADD CONSTRAINT meeting_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS meeting_org_idx ON meeting (organization_id);

-- meeting_bot
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM meeting_bot WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: meeting_bot still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE meeting_bot ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE meeting_bot ADD CONSTRAINT meeting_bot_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS meeting_bot_org_idx ON meeting_bot (organization_id);

-- meeting_note
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM meeting_note WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: meeting_note still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE meeting_note ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE meeting_note ADD CONSTRAINT meeting_note_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS meeting_note_org_idx ON meeting_note (organization_id);

-- meeting_recording
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM meeting_recording WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: meeting_recording still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE meeting_recording ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE meeting_recording ADD CONSTRAINT meeting_recording_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS meeting_recording_org_idx ON meeting_recording (organization_id);

-- message
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM message WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: message still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE message ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE message ADD CONSTRAINT message_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS message_org_idx ON message (organization_id);

-- notes_glossary
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM notes_glossary WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: notes_glossary still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE notes_glossary ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE notes_glossary ADD CONSTRAINT notes_glossary_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS notes_glossary_org_idx ON notes_glossary (organization_id);

-- org_group: none here, migration 138 holds NOT NULL, the FK and UNIQUE (organization_id, slug).

-- org_group_member
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM org_group_member WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: org_group_member still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE org_group_member ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE org_group_member ADD CONSTRAINT org_group_member_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS org_group_member_org_idx ON org_group_member (organization_id);

-- org_role_permission
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM org_role_permission WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: org_role_permission still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE org_role_permission ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE org_role_permission ADD CONSTRAINT org_role_permission_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS org_role_permission_org_idx ON org_role_permission (organization_id);

-- org_settings
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM org_settings WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: org_settings still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE org_settings ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE org_settings ADD CONSTRAINT org_settings_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS org_settings_org_idx ON org_settings (organization_id);

-- pending_actions
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pending_actions WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pending_actions still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pending_actions ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pending_actions ADD CONSTRAINT pending_actions_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pending_actions_org_idx ON pending_actions (organization_id);

-- pending_commit
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pending_commit WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pending_commit still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pending_commit ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pending_commit ADD CONSTRAINT pending_commit_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pending_commit_org_idx ON pending_commit (organization_id);

-- person
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM person WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: person still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE person ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE person ADD CONSTRAINT person_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS person_org_idx ON person (organization_id);

-- plugins
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM plugins WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: plugins still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE plugins ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE plugins ADD CONSTRAINT plugins_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS plugins_org_idx ON plugins (organization_id);

-- pm_activities
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_activities WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_activities still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_activities ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_activities ADD CONSTRAINT pm_activities_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_activities_org_idx ON pm_activities (organization_id);

-- pm_agent_run_activities
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_agent_run_activities WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_agent_run_activities still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_agent_run_activities ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_agent_run_activities ADD CONSTRAINT pm_agent_run_activities_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_agent_run_activities_org_idx ON pm_agent_run_activities (organization_id);

-- pm_agent_run_strands
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_agent_run_strands WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_agent_run_strands still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_agent_run_strands ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_agent_run_strands ADD CONSTRAINT pm_agent_run_strands_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_agent_run_strands_org_idx ON pm_agent_run_strands (organization_id);

-- pm_project_sequences
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_project_sequences WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_project_sequences still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_project_sequences ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_project_sequences ADD CONSTRAINT pm_project_sequences_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_project_sequences_org_idx ON pm_project_sequences (organization_id);

-- pm_sequence_reservations
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_sequence_reservations WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_sequence_reservations still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_sequence_reservations ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_sequence_reservations ADD CONSTRAINT pm_sequence_reservations_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_sequence_reservations_org_idx ON pm_sequence_reservations (organization_id);

-- pm_agent_runs
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_agent_runs WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_agent_runs still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_agent_runs ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_agent_runs ADD CONSTRAINT pm_agent_runs_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_agent_runs_org_idx ON pm_agent_runs (organization_id);

-- pm_change_log
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_change_log WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_change_log still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_change_log ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_change_log ADD CONSTRAINT pm_change_log_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_change_log_org_idx ON pm_change_log (organization_id);

-- pm_custom_fields
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_custom_fields WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_custom_fields still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_custom_fields ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_custom_fields ADD CONSTRAINT pm_custom_fields_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_custom_fields_org_idx ON pm_custom_fields (organization_id);

-- pm_intake
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_intake WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_intake still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_intake ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_intake ADD CONSTRAINT pm_intake_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_intake_org_idx ON pm_intake (organization_id);

-- pm_notifications
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_notifications WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_notifications still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_notifications ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_notifications ADD CONSTRAINT pm_notifications_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_notifications_org_idx ON pm_notifications (organization_id);

-- pm_project_grants
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_project_grants WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_project_grants still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_project_grants ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_project_grants ADD CONSTRAINT pm_project_grants_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_project_grants_org_idx ON pm_project_grants (organization_id);

-- pm_project_watchers
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_project_watchers WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_project_watchers still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_project_watchers ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_project_watchers ADD CONSTRAINT pm_project_watchers_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_project_watchers_org_idx ON pm_project_watchers (organization_id);

-- pm_projects
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_projects WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_projects still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_projects ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_projects ADD CONSTRAINT pm_projects_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_projects_org_idx ON pm_projects (organization_id);

-- pm_recurrences
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_recurrences WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_recurrences still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_recurrences ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_recurrences ADD CONSTRAINT pm_recurrences_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_recurrences_org_idx ON pm_recurrences (organization_id);

-- pm_report_recipients
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_report_recipients WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_report_recipients still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_report_recipients ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_report_recipients ADD CONSTRAINT pm_report_recipients_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_report_recipients_org_idx ON pm_report_recipients (organization_id);

-- pm_reports
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_reports WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_reports still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_reports ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_reports ADD CONSTRAINT pm_reports_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_reports_org_idx ON pm_reports (organization_id);

-- pm_tags
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_tags WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_tags still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_tags ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_tags ADD CONSTRAINT pm_tags_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_tags_org_idx ON pm_tags (organization_id);

-- pm_task_assignees
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_task_assignees WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_task_assignees still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_task_assignees ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_task_assignees ADD CONSTRAINT pm_task_assignees_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_task_assignees_org_idx ON pm_task_assignees (organization_id);

-- pm_task_attachments
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_task_attachments WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_task_attachments still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_task_attachments ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_task_attachments ADD CONSTRAINT pm_task_attachments_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_task_attachments_org_idx ON pm_task_attachments (organization_id);

-- pm_task_counters
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_task_counters WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_task_counters still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_task_counters ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_task_counters ADD CONSTRAINT pm_task_counters_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_task_counters_org_idx ON pm_task_counters (organization_id);

-- pm_task_links
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_task_links WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_task_links still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_task_links ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_task_links ADD CONSTRAINT pm_task_links_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_task_links_org_idx ON pm_task_links (organization_id);

-- pm_task_refs
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_task_refs WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_task_refs still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_task_refs ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_task_refs ADD CONSTRAINT pm_task_refs_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_task_refs_org_idx ON pm_task_refs (organization_id);

-- pm_release_events
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_release_events WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_release_events still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_release_events ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_release_events ADD CONSTRAINT pm_release_events_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_release_events_org_idx ON pm_release_events (organization_id);

-- pm_github_writeback
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_github_writeback WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_github_writeback still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_github_writeback ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_github_writeback ADD CONSTRAINT pm_github_writeback_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_github_writeback_org_idx ON pm_github_writeback (organization_id);

-- pm_task_personal
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_task_personal WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_task_personal still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_task_personal ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_task_personal ADD CONSTRAINT pm_task_personal_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_task_personal_org_idx ON pm_task_personal (organization_id);

-- pm_task_statuses
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_task_statuses WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_task_statuses still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_task_statuses ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_task_statuses ADD CONSTRAINT pm_task_statuses_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_task_statuses_org_idx ON pm_task_statuses (organization_id);

-- pm_task_tombstones
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_task_tombstones WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_task_tombstones still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_task_tombstones ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_task_tombstones ADD CONSTRAINT pm_task_tombstones_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_task_tombstones_org_idx ON pm_task_tombstones (organization_id);

-- pm_task_types
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_task_types WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_task_types still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_task_types ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_task_types ADD CONSTRAINT pm_task_types_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_task_types_org_idx ON pm_task_types (organization_id);

-- pm_task_watchers
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_task_watchers WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_task_watchers still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_task_watchers ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_task_watchers ADD CONSTRAINT pm_task_watchers_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_task_watchers_org_idx ON pm_task_watchers (organization_id);

-- pm_tasks
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_tasks WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_tasks still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_tasks ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_tasks ADD CONSTRAINT pm_tasks_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_tasks_org_idx ON pm_tasks (organization_id);

-- pm_view_task_positions
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_view_task_positions WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_view_task_positions still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_view_task_positions ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_view_task_positions ADD CONSTRAINT pm_view_task_positions_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_view_task_positions_org_idx ON pm_view_task_positions (organization_id);

-- pm_view_user_state
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_view_user_state WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_view_user_state still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_view_user_state ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_view_user_state ADD CONSTRAINT pm_view_user_state_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_view_user_state_org_idx ON pm_view_user_state (organization_id);

-- pm_views
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_views WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_views still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_views ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_views ADD CONSTRAINT pm_views_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_views_org_idx ON pm_views (organization_id);

-- project
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM project WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: project still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE project ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE project ADD CONSTRAINT project_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS project_org_idx ON project (organization_id);

-- summary_run
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM summary_run WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: summary_run still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE summary_run ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE summary_run ADD CONSTRAINT summary_run_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS summary_run_org_idx ON summary_run (organization_id);

-- task
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM task WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: task still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE task ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE task ADD CONSTRAINT task_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS task_org_idx ON task (organization_id);

-- task_accounts
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM task_accounts WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: task_accounts still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE task_accounts ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE task_accounts ADD CONSTRAINT task_accounts_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS task_accounts_org_idx ON task_accounts (organization_id);

-- transcript_segment
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM transcript_segment WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: transcript_segment still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE transcript_segment ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE transcript_segment ADD CONSTRAINT transcript_segment_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS transcript_segment_org_idx ON transcript_segment (organization_id);

-- user_permission_override
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM user_permission_override WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: user_permission_override still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE user_permission_override ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE user_permission_override ADD CONSTRAINT user_permission_override_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS user_permission_override_org_idx ON user_permission_override (organization_id);

-- user_role
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM user_role WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: user_role still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE user_role ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE user_role ADD CONSTRAINT user_role_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS user_role_org_idx ON user_role (organization_id);

-- wa_accounts
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM wa_accounts WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: wa_accounts still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE wa_accounts ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE wa_accounts ADD CONSTRAINT wa_accounts_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS wa_accounts_org_idx ON wa_accounts (organization_id);

-- wa_ai_drafts
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM wa_ai_drafts WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: wa_ai_drafts still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE wa_ai_drafts ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE wa_ai_drafts ADD CONSTRAINT wa_ai_drafts_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS wa_ai_drafts_org_idx ON wa_ai_drafts (organization_id);

-- wa_categories
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM wa_categories WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: wa_categories still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE wa_categories ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE wa_categories ADD CONSTRAINT wa_categories_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS wa_categories_org_idx ON wa_categories (organization_id);

-- wa_chat_avatars
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM wa_chat_avatars WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: wa_chat_avatars still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE wa_chat_avatars ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE wa_chat_avatars ADD CONSTRAINT wa_chat_avatars_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS wa_chat_avatars_org_idx ON wa_chat_avatars (organization_id);

-- wa_chat_labels
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM wa_chat_labels WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: wa_chat_labels still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE wa_chat_labels ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE wa_chat_labels ADD CONSTRAINT wa_chat_labels_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS wa_chat_labels_org_idx ON wa_chat_labels (organization_id);

-- wa_chat_status
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM wa_chat_status WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: wa_chat_status still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE wa_chat_status ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE wa_chat_status ADD CONSTRAINT wa_chat_status_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS wa_chat_status_org_idx ON wa_chat_status (organization_id);

-- wa_chats
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM wa_chats WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: wa_chats still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE wa_chats ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE wa_chats ADD CONSTRAINT wa_chats_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS wa_chats_org_idx ON wa_chats (organization_id);

-- wa_commitments
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM wa_commitments WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: wa_commitments still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE wa_commitments ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE wa_commitments ADD CONSTRAINT wa_commitments_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS wa_commitments_org_idx ON wa_commitments (organization_id);

-- wa_contacts
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM wa_contacts WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: wa_contacts still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE wa_contacts ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE wa_contacts ADD CONSTRAINT wa_contacts_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS wa_contacts_org_idx ON wa_contacts (organization_id);

-- wa_event
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM wa_event WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: wa_event still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE wa_event ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE wa_event ADD CONSTRAINT wa_event_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS wa_event_org_idx ON wa_event (organization_id);

-- wa_group_summaries
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM wa_group_summaries WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: wa_group_summaries still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE wa_group_summaries ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE wa_group_summaries ADD CONSTRAINT wa_group_summaries_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS wa_group_summaries_org_idx ON wa_group_summaries (organization_id);

-- wa_labels
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM wa_labels WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: wa_labels still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE wa_labels ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE wa_labels ADD CONSTRAINT wa_labels_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS wa_labels_org_idx ON wa_labels (organization_id);

-- wa_media
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM wa_media WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: wa_media still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE wa_media ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE wa_media ADD CONSTRAINT wa_media_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS wa_media_org_idx ON wa_media (organization_id);

-- wa_message_embeddings
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM wa_message_embeddings WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: wa_message_embeddings still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE wa_message_embeddings ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE wa_message_embeddings ADD CONSTRAINT wa_message_embeddings_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS wa_message_embeddings_org_idx ON wa_message_embeddings (organization_id);

-- wa_messages
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM wa_messages WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: wa_messages still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE wa_messages ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE wa_messages ADD CONSTRAINT wa_messages_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS wa_messages_org_idx ON wa_messages (organization_id);

-- wa_saved_replies
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM wa_saved_replies WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: wa_saved_replies still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE wa_saved_replies ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE wa_saved_replies ADD CONSTRAINT wa_saved_replies_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS wa_saved_replies_org_idx ON wa_saved_replies (organization_id);

-- wa_sync_log
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM wa_sync_log WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: wa_sync_log still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE wa_sync_log ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE wa_sync_log ADD CONSTRAINT wa_sync_log_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS wa_sync_log_org_idx ON wa_sync_log (organization_id);

-- wa_templates
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM wa_templates WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: wa_templates still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE wa_templates ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE wa_templates ADD CONSTRAINT wa_templates_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS wa_templates_org_idx ON wa_templates (organization_id);

-- whatsapp_bot_messages
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM whatsapp_bot_messages WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: whatsapp_bot_messages still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE whatsapp_bot_messages ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE whatsapp_bot_messages ADD CONSTRAINT whatsapp_bot_messages_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS whatsapp_bot_messages_org_idx ON whatsapp_bot_messages (organization_id);

-- whatsapp_member_links
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM whatsapp_member_links WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: whatsapp_member_links still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE whatsapp_member_links ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE whatsapp_member_links ADD CONSTRAINT whatsapp_member_links_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS whatsapp_member_links_org_idx ON whatsapp_member_links (organization_id);

-- whatsapp_pending_acts
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM whatsapp_pending_acts WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: whatsapp_pending_acts still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE whatsapp_pending_acts ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE whatsapp_pending_acts ADD CONSTRAINT whatsapp_pending_acts_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS whatsapp_pending_acts_org_idx ON whatsapp_pending_acts (organization_id);

-- workflow_modules
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM workflow_modules WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: workflow_modules still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE workflow_modules ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE workflow_modules ADD CONSTRAINT workflow_modules_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS workflow_modules_org_idx ON workflow_modules (organization_id);

-- workflow_run_pauses
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM workflow_run_pauses WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: workflow_run_pauses still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE workflow_run_pauses ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE workflow_run_pauses ADD CONSTRAINT workflow_run_pauses_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS workflow_run_pauses_org_idx ON workflow_run_pauses (organization_id);

-- workflow_runs
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM workflow_runs WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: workflow_runs still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE workflow_runs ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE workflow_runs ADD CONSTRAINT workflow_runs_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS workflow_runs_org_idx ON workflow_runs (organization_id);

-- workflow_triggers
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM workflow_triggers WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: workflow_triggers still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE workflow_triggers ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE workflow_triggers ADD CONSTRAINT workflow_triggers_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS workflow_triggers_org_idx ON workflow_triggers (organization_id);

-- workflow_versions
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM workflow_versions WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: workflow_versions still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE workflow_versions ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE workflow_versions ADD CONSTRAINT workflow_versions_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS workflow_versions_org_idx ON workflow_versions (organization_id);

-- workflows
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM workflows WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: workflows still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE workflows ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE workflows ADD CONSTRAINT workflows_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS workflows_org_idx ON workflows (organization_id);

-- my_day_card_state
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM my_day_card_state WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: my_day_card_state still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE my_day_card_state ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE my_day_card_state ADD CONSTRAINT my_day_card_state_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS my_day_card_state_org_idx ON my_day_card_state (organization_id);

-- my_day_judgments
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM my_day_judgments WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: my_day_judgments still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE my_day_judgments ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE my_day_judgments ADD CONSTRAINT my_day_judgments_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS my_day_judgments_org_idx ON my_day_judgments (organization_id);

-- reach_outbox
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM reach_outbox WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: reach_outbox still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE reach_outbox ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE reach_outbox ADD CONSTRAINT reach_outbox_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS reach_outbox_org_idx ON reach_outbox (organization_id);

-- reach_signal_log
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM reach_signal_log WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: reach_signal_log still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE reach_signal_log ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE reach_signal_log ADD CONSTRAINT reach_signal_log_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS reach_signal_log_org_idx ON reach_signal_log (organization_id);

-- artifact_member
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM artifact_member WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: artifact_member still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE artifact_member ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE artifact_member ADD CONSTRAINT artifact_member_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS artifact_member_org_idx ON artifact_member (organization_id);

-- artifact_shares
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM artifact_shares WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: artifact_shares still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE artifact_shares ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE artifact_shares ADD CONSTRAINT artifact_shares_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS artifact_shares_org_idx ON artifact_shares (organization_id);

-- artifacts
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM artifacts WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: artifacts still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE artifacts ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE artifacts ADD CONSTRAINT artifacts_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS artifacts_org_idx ON artifacts (organization_id);

-- reach_requests
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM reach_requests WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: reach_requests still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE reach_requests ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE reach_requests ADD CONSTRAINT reach_requests_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS reach_requests_org_idx ON reach_requests (organization_id);

-- kb_links
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM kb_links WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: kb_links still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE kb_links ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE kb_links ADD CONSTRAINT kb_links_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS kb_links_org_idx ON kb_links (organization_id);

-- kb_page_versions
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM kb_page_versions WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: kb_page_versions still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE kb_page_versions ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE kb_page_versions ADD CONSTRAINT kb_page_versions_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS kb_page_versions_org_idx ON kb_page_versions (organization_id);

-- kb_pages
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM kb_pages WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: kb_pages still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE kb_pages ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE kb_pages ADD CONSTRAINT kb_pages_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS kb_pages_org_idx ON kb_pages (organization_id);

-- kb_space_grants
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM kb_space_grants WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: kb_space_grants still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE kb_space_grants ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE kb_space_grants ADD CONSTRAINT kb_space_grants_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS kb_space_grants_org_idx ON kb_space_grants (organization_id);

-- kb_spaces
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM kb_spaces WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: kb_spaces still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE kb_spaces ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE kb_spaces ADD CONSTRAINT kb_spaces_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS kb_spaces_org_idx ON kb_spaces (organization_id);

-- kb_chunks
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM kb_chunks WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: kb_chunks still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE kb_chunks ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE kb_chunks ADD CONSTRAINT kb_chunks_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS kb_chunks_org_idx ON kb_chunks (organization_id);

-- crm_field_fill
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_field_fill WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_field_fill still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_field_fill ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_field_fill ADD CONSTRAINT crm_field_fill_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_field_fill_org_idx ON crm_field_fill (organization_id);
-- crm_mapping_plans
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_mapping_plans WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_mapping_plans still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_mapping_plans ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_mapping_plans ADD CONSTRAINT crm_mapping_plans_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_mapping_plans_org_idx ON crm_mapping_plans (organization_id);

-- crm_note_labels
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_note_labels WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_note_labels still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_note_labels ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_note_labels ADD CONSTRAINT crm_note_labels_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_note_labels_org_idx ON crm_note_labels (organization_id);

-- crm_note_vectors
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_note_vectors WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_note_vectors still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_note_vectors ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_note_vectors ADD CONSTRAINT crm_note_vectors_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_note_vectors_org_idx ON crm_note_vectors (organization_id);

-- crm_digests
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_digests WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_digests still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_digests ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_digests ADD CONSTRAINT crm_digests_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_digests_org_idx ON crm_digests (organization_id);

-- crm_business_rules
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_business_rules WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_business_rules still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_business_rules ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_business_rules ADD CONSTRAINT crm_business_rules_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_business_rules_org_idx ON crm_business_rules (organization_id);

-- email_draft_sends
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_draft_sends WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_draft_sends still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_draft_sends ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_draft_sends ADD CONSTRAINT email_draft_sends_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_draft_sends_org_idx ON email_draft_sends (organization_id);

-- email_scheduled_sends
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_scheduled_sends WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_scheduled_sends still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_scheduled_sends ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_scheduled_sends ADD CONSTRAINT email_scheduled_sends_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_scheduled_sends_org_idx ON email_scheduled_sends (organization_id);

-- kb_favorites
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM kb_favorites WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: kb_favorites still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE kb_favorites ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE kb_favorites ADD CONSTRAINT kb_favorites_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS kb_favorites_org_idx ON kb_favorites (organization_id);

-- kb_page_proposals
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM kb_page_proposals WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: kb_page_proposals still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE kb_page_proposals ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE kb_page_proposals ADD CONSTRAINT kb_page_proposals_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS kb_page_proposals_org_idx ON kb_page_proposals (organization_id);

-- kb_gaps
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM kb_gaps WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: kb_gaps still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE kb_gaps ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE kb_gaps ADD CONSTRAINT kb_gaps_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS kb_gaps_org_idx ON kb_gaps (organization_id);

-- email_mailbox_grants
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_mailbox_grants WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_mailbox_grants still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_mailbox_grants ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_mailbox_grants ADD CONSTRAINT email_mailbox_grants_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_mailbox_grants_org_idx ON email_mailbox_grants (organization_id);

-- email_thread_assignments
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_thread_assignments WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_thread_assignments still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_thread_assignments ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_thread_assignments ADD CONSTRAINT email_thread_assignments_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_thread_assignments_org_idx ON email_thread_assignments (organization_id);

-- email_send_log
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_send_log WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_send_log still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_send_log ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_send_log ADD CONSTRAINT email_send_log_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_send_log_org_idx ON email_send_log (organization_id);

-- email_mailbox_member_prefs
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_mailbox_member_prefs WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_mailbox_member_prefs still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_mailbox_member_prefs ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_mailbox_member_prefs ADD CONSTRAINT email_mailbox_member_prefs_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_mailbox_member_prefs_org_idx ON email_mailbox_member_prefs (organization_id);

-- kb_entities
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM kb_entities WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: kb_entities still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE kb_entities ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE kb_entities ADD CONSTRAINT kb_entities_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS kb_entities_org_idx ON kb_entities (organization_id);

-- kb_sources
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM kb_sources WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: kb_sources still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE kb_sources ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE kb_sources ADD CONSTRAINT kb_sources_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS kb_sources_org_idx ON kb_sources (organization_id);

-- kb_source_nodes
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM kb_source_nodes WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: kb_source_nodes still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE kb_source_nodes ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE kb_source_nodes ADD CONSTRAINT kb_source_nodes_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS kb_source_nodes_org_idx ON kb_source_nodes (organization_id);

-- push_subscriptions
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM push_subscriptions WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: push_subscriptions still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE push_subscriptions ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE push_subscriptions ADD CONSTRAINT push_subscriptions_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS push_subscriptions_org_idx ON push_subscriptions (organization_id);

-- reminders
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM reminders WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: reminders still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE reminders ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE reminders ADD CONSTRAINT reminders_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS reminders_org_idx ON reminders (organization_id);

-- reminder_events
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM reminder_events WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: reminder_events still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE reminder_events ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE reminder_events ADD CONSTRAINT reminder_events_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS reminder_events_org_idx ON reminder_events (organization_id);

-- kb_sync_cursors
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM kb_sync_cursors WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: kb_sync_cursors still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE kb_sync_cursors ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE kb_sync_cursors ADD CONSTRAINT kb_sync_cursors_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS kb_sync_cursors_org_idx ON kb_sync_cursors (organization_id);

-- kb_sync_runs
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM kb_sync_runs WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: kb_sync_runs still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE kb_sync_runs ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE kb_sync_runs ADD CONSTRAINT kb_sync_runs_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS kb_sync_runs_org_idx ON kb_sync_runs (organization_id);

-- kb_node_access
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM kb_node_access WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: kb_node_access still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE kb_node_access ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE kb_node_access ADD CONSTRAINT kb_node_access_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS kb_node_access_org_idx ON kb_node_access (organization_id);

-- jobs
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM jobs WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: jobs still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE jobs ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE jobs ADD CONSTRAINT jobs_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS jobs_org_idx ON jobs (organization_id);

-- unattended_incidents
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM unattended_incidents WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: unattended_incidents still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE unattended_incidents ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE unattended_incidents ADD CONSTRAINT unattended_incidents_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS unattended_incidents_org_idx ON unattended_incidents (organization_id);

-- unattended_runs
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM unattended_runs WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: unattended_runs still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE unattended_runs ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE unattended_runs ADD CONSTRAINT unattended_runs_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS unattended_runs_org_idx ON unattended_runs (organization_id);

-- brief_runs
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM brief_runs WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: brief_runs still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE brief_runs ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE brief_runs ADD CONSTRAINT brief_runs_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS brief_runs_org_idx ON brief_runs (organization_id);

-- brief_claims
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM brief_claims WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: brief_claims still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE brief_claims ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE brief_claims ADD CONSTRAINT brief_claims_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS brief_claims_org_idx ON brief_claims (organization_id);

-- studio_skills
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM studio_skills WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: studio_skills still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE studio_skills ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE studio_skills ADD CONSTRAINT studio_skills_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS studio_skills_org_idx ON studio_skills (organization_id);

-- studio_skill_versions
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM studio_skill_versions WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: studio_skill_versions still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE studio_skill_versions ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE studio_skill_versions ADD CONSTRAINT studio_skill_versions_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS studio_skill_versions_org_idx ON studio_skill_versions (organization_id);

-- studio_skill_runs
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM studio_skill_runs WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: studio_skill_runs still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE studio_skill_runs ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE studio_skill_runs ADD CONSTRAINT studio_skill_runs_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS studio_skill_runs_org_idx ON studio_skill_runs (organization_id);

-- package_install
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM package_install WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: package_install still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE package_install ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE package_install ADD CONSTRAINT package_install_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS package_install_org_idx ON package_install (organization_id);

-- package_contribution
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM package_contribution WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: package_contribution still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE package_contribution ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE package_contribution ADD CONSTRAINT package_contribution_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS package_contribution_org_idx ON package_contribution (organization_id);

-- studio_objects
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM studio_objects WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: studio_objects still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE studio_objects ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE studio_objects ADD CONSTRAINT studio_objects_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS studio_objects_org_idx ON studio_objects (organization_id);

-- studio_batch_items
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM studio_batch_items WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: studio_batch_items still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE studio_batch_items ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE studio_batch_items ADD CONSTRAINT studio_batch_items_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS studio_batch_items_org_idx ON studio_batch_items (organization_id);

-- studio_batches
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM studio_batches WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: studio_batches still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE studio_batches ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE studio_batches ADD CONSTRAINT studio_batches_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS studio_batches_org_idx ON studio_batches (organization_id);

-- studio_saved_views
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM studio_saved_views WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: studio_saved_views still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE studio_saved_views ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE studio_saved_views ADD CONSTRAINT studio_saved_views_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS studio_saved_views_org_idx ON studio_saved_views (organization_id);

-- studio_object_counters
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM studio_object_counters WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: studio_object_counters still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE studio_object_counters ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE studio_object_counters ADD CONSTRAINT studio_object_counters_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS studio_object_counters_org_idx ON studio_object_counters (organization_id);

-- studio_mcp_tool_approvals
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM studio_mcp_tool_approvals WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: studio_mcp_tool_approvals still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE studio_mcp_tool_approvals ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE studio_mcp_tool_approvals ADD CONSTRAINT studio_mcp_tool_approvals_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS studio_mcp_tool_approvals_org_idx ON studio_mcp_tool_approvals (organization_id);

-- studio_record_files
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM studio_record_files WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: studio_record_files still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE studio_record_files ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE studio_record_files ADD CONSTRAINT studio_record_files_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS studio_record_files_org_idx ON studio_record_files (organization_id);

-- studio_object_fields
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM studio_object_fields WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: studio_object_fields still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE studio_object_fields ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE studio_object_fields ADD CONSTRAINT studio_object_fields_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS studio_object_fields_org_idx ON studio_object_fields (organization_id);

-- studio_records
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM studio_records WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: studio_records still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE studio_records ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE studio_records ADD CONSTRAINT studio_records_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS studio_records_org_idx ON studio_records (organization_id);

-- studio_record_changes
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM studio_record_changes WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: studio_record_changes still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE studio_record_changes ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE studio_record_changes ADD CONSTRAINT studio_record_changes_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS studio_record_changes_org_idx ON studio_record_changes (organization_id);

-- studio_record_hot
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM studio_record_hot WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: studio_record_hot still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE studio_record_hot ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE studio_record_hot ADD CONSTRAINT studio_record_hot_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS studio_record_hot_org_idx ON studio_record_hot (organization_id);

-- studio_org_usage
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM studio_org_usage WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: studio_org_usage still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE studio_org_usage ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE studio_org_usage ADD CONSTRAINT studio_org_usage_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS studio_org_usage_org_idx ON studio_org_usage (organization_id);

-- goal_records
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM goal_records WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: goal_records still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE goal_records ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE goal_records ADD CONSTRAINT goal_records_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS goal_records_org_idx ON goal_records (organization_id);

-- pm_project_authorities
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_project_authorities WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_project_authorities still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_project_authorities ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_project_authorities ADD CONSTRAINT pm_project_authorities_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_project_authorities_org_idx ON pm_project_authorities (organization_id);

-- pm_decisions
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_decisions WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_decisions still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_decisions ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_decisions ADD CONSTRAINT pm_decisions_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_decisions_org_idx ON pm_decisions (organization_id);

-- pm_agent_guidance
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_agent_guidance WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_agent_guidance still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_agent_guidance ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_agent_guidance ADD CONSTRAINT pm_agent_guidance_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_agent_guidance_org_idx ON pm_agent_guidance (organization_id);

-- crm_change_log
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_change_log WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_change_log still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_change_log ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_change_log ADD CONSTRAINT crm_change_log_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_change_log_org_idx ON crm_change_log (organization_id);

-- package_field_value
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM package_field_value WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: package_field_value still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE package_field_value ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE package_field_value ADD CONSTRAINT package_field_value_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS package_field_value_org_idx ON package_field_value (organization_id);

-- pm_agent_policies
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_agent_policies WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_agent_policies still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_agent_policies ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_agent_policies ADD CONSTRAINT pm_agent_policies_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_agent_policies_org_idx ON pm_agent_policies (organization_id);

-- pm_cycles
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_cycles WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_cycles still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_cycles ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_cycles ADD CONSTRAINT pm_cycles_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_cycles_org_idx ON pm_cycles (organization_id);

-- pm_cycle_tasks
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_cycle_tasks WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_cycle_tasks still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_cycle_tasks ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_cycle_tasks ADD CONSTRAINT pm_cycle_tasks_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_cycle_tasks_org_idx ON pm_cycle_tasks (organization_id);

-- pm_cycle_committed
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_cycle_committed WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_cycle_committed still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_cycle_committed ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_cycle_committed ADD CONSTRAINT pm_cycle_committed_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_cycle_committed_org_idx ON pm_cycle_committed (organization_id);

-- pm_cycle_capacity
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_cycle_capacity WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_cycle_capacity still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_cycle_capacity ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_cycle_capacity ADD CONSTRAINT pm_cycle_capacity_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_cycle_capacity_org_idx ON pm_cycle_capacity (organization_id);

-- email_signature_images
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_signature_images WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_signature_images still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_signature_images ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_signature_images ADD CONSTRAINT email_signature_images_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_signature_images_org_idx ON email_signature_images (organization_id);

-- pm_project_updates
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_project_updates WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_project_updates still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_project_updates ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_project_updates ADD CONSTRAINT pm_project_updates_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_project_updates_org_idx ON pm_project_updates (organization_id);

-- pm_templates
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_templates WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_templates still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_templates ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_templates ADD CONSTRAINT pm_templates_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_templates_org_idx ON pm_templates (organization_id);

-- pm_template_applies
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_template_applies WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_template_applies still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_template_applies ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_template_applies ADD CONSTRAINT pm_template_applies_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_template_applies_org_idx ON pm_template_applies (organization_id);

-- pm_plan_applies
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_plan_applies WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_plan_applies still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_plan_applies ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_plan_applies ADD CONSTRAINT pm_plan_applies_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_plan_applies_org_idx ON pm_plan_applies (organization_id);

-- pm_agent_run_log
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_agent_run_log WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_agent_run_log still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_agent_run_log ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_agent_run_log ADD CONSTRAINT pm_agent_run_log_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_agent_run_log_org_idx ON pm_agent_run_log (organization_id);

-- crm_lead_pipeline_stages
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_lead_pipeline_stages WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_lead_pipeline_stages still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_lead_pipeline_stages ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_lead_pipeline_stages ADD CONSTRAINT crm_lead_pipeline_stages_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_lead_pipeline_stages_org_idx ON crm_lead_pipeline_stages (organization_id);

-- email_signature_settings
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_signature_settings WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: email_signature_settings still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE email_signature_settings ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE email_signature_settings ADD CONSTRAINT email_signature_settings_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS email_signature_settings_org_idx ON email_signature_settings (organization_id);

-- pm_epic_contracts
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_epic_contracts WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_epic_contracts still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_epic_contracts ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_epic_contracts ADD CONSTRAINT pm_epic_contracts_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_epic_contracts_org_idx ON pm_epic_contracts (organization_id);

-- failure_events
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM failure_events WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: failure_events still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE failure_events ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE failure_events ADD CONSTRAINT failure_events_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS failure_events_org_idx ON failure_events (organization_id);

-- failure_org_days
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM failure_org_days WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: failure_org_days still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE failure_org_days ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE failure_org_days ADD CONSTRAINT failure_org_days_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS failure_org_days_org_idx ON failure_org_days (organization_id);

-- focus_sessions
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM focus_sessions WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: focus_sessions still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE focus_sessions ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE focus_sessions ADD CONSTRAINT focus_sessions_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS focus_sessions_org_idx ON focus_sessions (organization_id);

-- tool_gaps
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM tool_gaps WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: tool_gaps still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE tool_gaps ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE tool_gaps ADD CONSTRAINT tool_gaps_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS tool_gaps_org_idx ON tool_gaps (organization_id);

-- user_tool_runs
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM user_tool_runs WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: user_tool_runs still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE user_tool_runs ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE user_tool_runs ADD CONSTRAINT user_tool_runs_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS user_tool_runs_org_idx ON user_tool_runs (organization_id);

-- member_action
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM member_action WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: member_action still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE member_action ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE member_action ADD CONSTRAINT member_action_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS member_action_org_idx ON member_action (organization_id);

-- kb_documents
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM kb_documents WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: kb_documents still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE kb_documents ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE kb_documents ADD CONSTRAINT kb_documents_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS kb_documents_org_idx ON kb_documents (organization_id);

-- kb_source_includes
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM kb_source_includes WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: kb_source_includes still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE kb_source_includes ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE kb_source_includes ADD CONSTRAINT kb_source_includes_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS kb_source_includes_org_idx ON kb_source_includes (organization_id);

-- agent_box_health
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM agent_box_health WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: agent_box_health still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE agent_box_health ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE agent_box_health ADD CONSTRAINT agent_box_health_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS agent_box_health_org_idx ON agent_box_health (organization_id);

-- pm_task_vectors
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_task_vectors WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_task_vectors still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_task_vectors ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_task_vectors ADD CONSTRAINT pm_task_vectors_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_task_vectors_org_idx ON pm_task_vectors (organization_id);

-- pm_alignment_findings
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_alignment_findings WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_alignment_findings still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_alignment_findings ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_alignment_findings ADD CONSTRAINT pm_alignment_findings_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_alignment_findings_org_idx ON pm_alignment_findings (organization_id);

-- pm_agent_dispatches
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_agent_dispatches WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_agent_dispatches still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_agent_dispatches ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_agent_dispatches ADD CONSTRAINT pm_agent_dispatches_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_agent_dispatches_org_idx ON pm_agent_dispatches (organization_id);

-- pm_agent_dispatch_runs
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_agent_dispatch_runs WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_agent_dispatch_runs still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_agent_dispatch_runs ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_agent_dispatch_runs ADD CONSTRAINT pm_agent_dispatch_runs_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_agent_dispatch_runs_org_idx ON pm_agent_dispatch_runs (organization_id);

-- pm_answer_stand_ins
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_answer_stand_ins WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_answer_stand_ins still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_answer_stand_ins ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_answer_stand_ins ADD CONSTRAINT pm_answer_stand_ins_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_answer_stand_ins_org_idx ON pm_answer_stand_ins (organization_id);

-- pm_agent_run_notices
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_agent_run_notices WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_agent_run_notices still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_agent_run_notices ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_agent_run_notices ADD CONSTRAINT pm_agent_run_notices_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_agent_run_notices_org_idx ON pm_agent_run_notices (organization_id);

-- pm_agent_run_starts
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_agent_run_starts WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_agent_run_starts still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_agent_run_starts ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_agent_run_starts ADD CONSTRAINT pm_agent_run_starts_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_agent_run_starts_org_idx ON pm_agent_run_starts (organization_id);

-- pm_agent_run_seen
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pm_agent_run_seen WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: pm_agent_run_seen still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE pm_agent_run_seen ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE pm_agent_run_seen ADD CONSTRAINT pm_agent_run_seen_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS pm_agent_run_seen_org_idx ON pm_agent_run_seen (organization_id);

-- studio_draft_blobs
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM studio_draft_blobs WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: studio_draft_blobs still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE studio_draft_blobs ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE studio_draft_blobs ADD CONSTRAINT studio_draft_blobs_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS studio_draft_blobs_org_idx ON studio_draft_blobs (organization_id);

-- studio_draft_revisions
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM studio_draft_revisions WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: studio_draft_revisions still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE studio_draft_revisions ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE studio_draft_revisions ADD CONSTRAINT studio_draft_revisions_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS studio_draft_revisions_org_idx ON studio_draft_revisions (organization_id);

-- studio_org_account_approvals
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM studio_org_account_approvals WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: studio_org_account_approvals still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE studio_org_account_approvals ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE studio_org_account_approvals ADD CONSTRAINT studio_org_account_approvals_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS studio_org_account_approvals_org_idx ON studio_org_account_approvals (organization_id);

-- studio_package_logos
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM studio_package_logos WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: studio_package_logos still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE studio_package_logos ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE studio_package_logos ADD CONSTRAINT studio_package_logos_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS studio_package_logos_org_idx ON studio_package_logos (organization_id);

-- crm_form_pictures
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_form_pictures WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_form_pictures still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_form_pictures ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_form_pictures ADD CONSTRAINT crm_form_pictures_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_form_pictures_org_idx ON crm_form_pictures (organization_id);

-- crm_form_versions
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm_form_versions WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION 'MT-1b: crm_form_versions still has unowned rows — run phase 2 (backfill) to completion first';
    END IF;
END $$;
ALTER TABLE crm_form_versions ALTER COLUMN organization_id SET NOT NULL;
ALTER TABLE crm_form_versions ADD CONSTRAINT crm_form_versions_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS crm_form_versions_org_idx ON crm_form_versions (organization_id);
