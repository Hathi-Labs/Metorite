-- ============================================================================
-- MT-1b · phase 1/4 add_columns — GENERATED, DO NOT EDIT BY HAND
-- ============================================================================
-- Regenerate with: uv run python scripts/gen_tenant_migration.py
-- Spec: project-docs/specs/saas_multitenancy.md §1.3 · MT-1b · WS-29 · D15
--
-- Nullable ADD COLUMN. No table scan, no lock of consequence. Safe to apply on a live system.
--
-- Tables in this phase: 209
--
-- ⚠️ NOT a numbered migration. `apply_migrations.sh` does not replay this
-- directory. Promoting it is a deliberate act taken against a database in a
-- maintenance window — see the module docstring of the generator for the
-- outage that makes that non-negotiable.
-- ============================================================================


ALTER TABLE access_request
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE action_item
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE agent_avatars
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE agent_blob
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE agent_connection
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE agent_file_history
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE agent_run
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE agent_skill_setting
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE api_org_templates
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE app_audit
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE app_data
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE app_files
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE app_grants
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE app_pins
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE app_tool_grants
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE app_user
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE app_versions
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE apps
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE audit_event
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE calendar_entries
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE calendar_entry_attendees
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE calendar_task_links
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE chat_card_record
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE chat_join_log
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE chat_message
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE chat_pending_ask
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE chat_session
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE chat_session_agent
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE chat_session_member
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE chat_session_participant
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE chat_topic
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE connection_semantic_models
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE copilot_config
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE copilot_event
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_activities
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_auto_lead_cursors
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_contacts
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_deal_contacts
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_deal_statuses
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_deals
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_field_defs
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_lead_statuses
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_leads
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_lost_reasons
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_companies
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_settings
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_status_changes
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_sync_cursors
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_sync_runs
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_pipeline_stages
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_pipelines
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_source_profiles
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_views
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_module_records
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_field_rules
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_field_sections
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_convert_mappings
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_zoho_tombstones
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE custom_api_definitions
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE customer
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE deal
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE dynamic_agents
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_accounts
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_actions
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_ai_drafts
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_assistant_settings
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_attachment_texts
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_attachments
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_cold_senders
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_contacts
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_embedding_bits
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_embeddings
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_executed_rules
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_folders
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_insights
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_knowledge
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_learned_patterns
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_mailbox_purges
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_messages
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_newsletters
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_rule_guidance
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_rule_patterns
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_rules
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_senders
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_sync_log
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_thread_counterparts
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_thread_status
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_voice_profiles
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE attachments
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE calendar_day_state
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE my_tasks_horizons
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE people
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE people_absences
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE people_credentials
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE people_resumes
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE people_skills
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE my_tasks_reviews
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE calendar_rollover_log
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_github_issues
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_github_repos
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_import_runs
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE maf_agent_session
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE user_settings
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE integration_attention
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE integration_connections
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE live_session
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE meeting
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE meeting_bot
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE meeting_note
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE meeting_recording
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE message
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE notes_glossary
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE org_group
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE org_group_member
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE org_role_permission
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE org_settings
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pending_actions
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pending_commit
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE person
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE plugins
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_activities
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_agent_run_activities
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_agent_run_strands
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_project_sequences
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_sequence_reservations
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_agent_runs
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_change_log
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_custom_fields
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_intake
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_notifications
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_project_grants
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_project_watchers
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_projects
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_recurrences
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_report_recipients
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_reports
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_tags
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_task_assignees
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_task_attachments
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_task_counters
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_task_links
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_task_refs
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_release_events
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_github_writeback
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_task_personal
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_task_statuses
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_task_tombstones
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_task_types
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_task_watchers
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_tasks
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_view_task_positions
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_view_user_state
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_views
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE project
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE summary_run
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE task
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE task_accounts
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE transcript_segment
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE user_permission_override
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE user_role
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE wa_accounts
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE wa_ai_drafts
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE wa_categories
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE wa_chat_avatars
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE wa_chat_labels
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE wa_chat_status
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE wa_chats
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE wa_commitments
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE wa_contacts
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE wa_event
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE wa_group_summaries
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE wa_labels
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE wa_media
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE wa_message_embeddings
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE wa_messages
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE wa_saved_replies
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE wa_sync_log
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE wa_templates
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE whatsapp_bot_messages
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE whatsapp_member_links
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE whatsapp_pending_acts
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE workflow_modules
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE workflow_run_pauses
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE workflow_runs
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE workflow_triggers
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE workflow_versions
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE workflows
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE my_day_card_state
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE my_day_judgments
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE reach_outbox
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE reach_signal_log
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE artifact_member
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE artifact_shares
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE artifacts
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE reach_requests
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE kb_links
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE kb_page_versions
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE kb_pages
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE kb_space_grants
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE kb_spaces
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE kb_chunks
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_field_fill
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_mapping_plans
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_note_labels
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_note_vectors
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_digests
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_business_rules
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_draft_sends
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_scheduled_sends
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE kb_favorites
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE kb_page_proposals
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE kb_gaps
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_mailbox_grants
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_thread_assignments
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_send_log
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_mailbox_member_prefs
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE kb_entities
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE kb_sources
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE kb_source_nodes
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE push_subscriptions
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE reminders
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE reminder_events
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE kb_sync_cursors
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE kb_sync_runs
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE kb_node_access
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE jobs
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE unattended_incidents
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE unattended_runs
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE brief_runs
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE brief_claims
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE studio_skills
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE studio_skill_versions
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE studio_skill_runs
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE package_install
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE package_contribution
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE studio_objects
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE studio_batch_items
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE studio_batches
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE studio_saved_views
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE studio_object_counters
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE studio_mcp_tool_approvals
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE studio_record_files
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE studio_object_fields
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE studio_records
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE studio_record_changes
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE studio_record_hot
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE studio_org_usage
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE goal_records
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_project_authorities
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_decisions
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_agent_guidance
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_change_log
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE package_field_value
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_agent_policies
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_cycles
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_cycle_tasks
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_cycle_committed
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_cycle_capacity
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_signature_images
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_project_updates
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_templates
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_template_applies
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_plan_applies
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_agent_run_log
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_lead_pipeline_stages
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE email_signature_settings
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_epic_contracts
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE failure_events
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE failure_org_days
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE focus_sessions
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE tool_gaps
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE user_tool_runs
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE member_action
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE kb_documents
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE kb_source_includes
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE agent_box_health
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_task_vectors
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_alignment_findings
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_agent_dispatches
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_agent_dispatch_runs
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_answer_stand_ins
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_agent_run_notices
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_agent_run_starts
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE pm_agent_run_seen
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE studio_draft_blobs
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE studio_draft_revisions
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE studio_org_account_approvals
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE studio_package_logos
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_form_pictures
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;

ALTER TABLE crm_form_versions
    ADD COLUMN IF NOT EXISTS organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;
