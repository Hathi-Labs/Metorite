/**
 * ── THE ONE "THE ASSISTANT WROTE" SIGNAL ───────────────────────────────────
 *
 * Task #124. A create, update or delete that the assistant makes through a
 * tool must show in the open app at once. Before this module only Projects
 * did, and only through a receipt card: `announceChange` in
 * `ProjectToolCards` raised `PROJECTS_CHANGED_EVENT` when a fresh card drew in
 * the chat. CRM, Email, Calendar, Knowledge and Artifacts had no listener, so
 * a member read a stale list until a manual reload.
 *
 * THE DESIGN, and it adds no second path:
 *
 *   1. The chat stream (`useAgentChat`) calls `noteToolStart` and
 *      `noteToolEnd` on its LIVE loop. A replay never calls them.
 *   2. A tool that ended with success and is a write maps to the apps it
 *      changes (`appsForWrite`). The map is here, in one table.
 *   3. `announceAssistantWrite` raises `ASSISTANT_WROTE_EVENT` with those apps.
 *   4. `wireLiveRefresh` (`lib/liveRefresh.ts`) listens for it, next to the
 *      Projects event it already listened for. An app that calls
 *      `useLiveRefresh(run, app)` re-reads at once.
 *
 * A tool that no table row names reads as a read, so it signals nothing. The
 * fence `assistantWrites.test.ts` holds every write tool of `chatPlacement`
 * on a row, and every live app that has write tools on a `useLiveRefresh`.
 *
 * Pure and DOM-guarded, so the node-env vitest holds it.
 */

import { TEAM_PATH } from "@/app/settings/organization/lib/whatsappTeam";
import { linkChanged } from "@/lib/notificationSettings";
import { PAUSE_PATH } from "@/lib/shell/pauseRules";
import { APP_REQUESTS_KEY } from "@/app/integrations/lib/appRequests";
import { placementOf } from "@/lib/chatPlacement";
import { invalidate } from "@/lib/dataCache";
import { APP_PAGE_KEY_PREFIX, isLiveDoorKey } from "@/lib/studio/liveKey";
import { bareToolName } from "@/lib/toolSteps";

/** The window event name. */
export const ASSISTANT_WROTE_EVENT = "cc-assistant-wrote";

/** The live apps (`nav.ts`, launch `live`) that can show an assistant write. */
export type LiveApp =
  | "projects"
  | "tasks"
  | "calendar"
  | "email"
  | "crm"
  | "knowledge"
  | "artifacts"
  | "studio";

/**
 * Live apps that no assistant tool writes to, with the reason. The fence
 * reads this so a new write tool for one of them has to leave the list.
 */
export const APPS_WITHOUT_WRITE_TOOLS: Readonly<Record<string, string>> = {
  "team-chats": "the four tools of the pack `team-chats` only read. The add-group job opens the form and saves nothing.",
  people: "no assistant tool writes a person. `people_for` is a read, and the profile tools write the settings page.",
  "company-map": "the Company map only reads deals and leads. A CRM write changes the CRM app, and the map reads the new figures on its next load.",
};

/** Email write tools (`chatPlacement.ts`, the Email block of WRITE). */
const EMAIL_WRITES: ReadonlySet<string> = new Set([
  "digest", "generate_writing_style", "draft_reply", "draft_email", "create_rule", "update_rule",
  "update_assistant_settings", "create_rules_from_prompt", "manage_inbox", "apply_labels",
  "move_to_folder", "create_label", "send_email", "compose_reply", "forward_email", "send_reply",
  "send_draft", "delete_rule", "reset_rules", "run_rules_now", "run_rules", "update_rule_state",
  "resolve_execution", "learn_rule_pattern", "install_default_rules", "process_past_emails",
  "approve_execution", "reject_execution", "undo_execution", "import_artifact", "add_knowledge",
  "update_knowledge", "save_knowledge", "delete_knowledge", "delete_learned_pattern",
  "delete_rule_pattern", "forget_pattern", "find_follow_ups", "mark_thread_done",
  "reclassify_reply_zero", "unsubscribe_sender", "keep_newsletter", "set_cold_sender",
  "set_sender_status", "categorize_senders", "send_digest", "sync_account", "resync_account",
]);

/**
 * CRM write tools (`agent-crm`). Each asks the member first, but a draft web
 * form saves at once (CRM-M10 WF-6a). A new pipeline
 * (CRM-M3a) wakes the pipeline read, so an open Deals board shows the switcher.
 * A stage or a lost reason (CRM-M2e) changes the CRM app, so the CRM re-reads.
 * A field rule or a plan version (CRM-M2f, CRM-M2i) changes the Field map, so
 * the CRM re-reads. An answer of a setup question (CRM-M2h) changes it too.
 */
const CRM_WRITES: ReadonlySet<string> = new Set([
  "create_lead", "update_deal_status", "log_activity", "convert_lead",
  // P-3 (task 3954): a suggestion of the field map changes what a list shows.
  "crm_decide_suggestion", "crm_rerun_analysis",
  "crm_update_record", "crm_update_task", "crm_create_pipeline",
  // CRM-SET SET-1a (task 6263): a whole setup of pipelines and stages, and its Undo.
  "crm_apply_setup",
  "crm_edit_status", "crm_edit_lost_reason",
  // Task 3994: a delete of a stage or a lost reason, and a new stage order.
  "crm_delete_status", "crm_delete_lost_reason", "crm_order_statuses",
  // Task 3952: a field, a section, the order of a form, and the lead conversion map.
  "crm_edit_field", "crm_retire_field", "crm_edit_field_section",
  "crm_delete_field_section", "crm_order_fields", "crm_map_conversion_field",
  "crm_edit_field_rule", "crm_draft_mapping_plan", "crm_approve_mapping_plan",
  "crm_restore_mapping_plan",
  "crm_answer_setup_question",
  "crm_dismiss_question",
  "crm_accept_best_guesses",
  // P-3e (task 3955): the Undo of a dismissal, the clear of a pick, a change of an answer.
  "crm_undo_dismissal",
  "crm_clear_my_question_pick",
  "crm_change_setup_answer",
  // P-3f (task 3956): a business rule, and a saved view of a list.
  "crm_edit_rule", "crm_delete_rule", "crm_edit_view", "crm_delete_view",
  // P-3g (task 3957): a record delete, a module record edit, and a deal contact.
  "crm_delete_record", "crm_update_module_record", "crm_add_deal_contact",
  "crm_remove_deal_contact",
  // P-3h (task 3958): Sync now, and the hold of one module of the Zoho sync.
  "crm_sync_now", "crm_set_module_sync",
  // P-3i (task 3959): the rename of a record type.
  "crm_rename_records",
  // CRM-M10 S10b (task 5352): the seven writes of a web form.
  "crm_create_form", "crm_update_form", "crm_pause_form", "crm_publish_form",
  "crm_close_form", "crm_new_form_link", "crm_delete_form",
  // CRX-1b (task 2734): a module that a company makes, and a record of one.
  "crm_create_module", "crm_add_module_record",
  // WF-2d (task 5897): a module from the questions of a form.
  "crm_module_from_form",
  // WF-3c (task 6092): the changes of a live form.
  "crm_publish_form_changes", "crm_restore_form",
  // CRX 10f-1 (task 6199): a price of a catalog product.
  "crm_add_price", "crm_change_price",
  // CRX 10g-4 (task 7297): a draft quote of a deal.
  "crm_make_quote",
  // CRX 10g-7 (task 7538): the GST rate and the code of a product.
  "crm_set_product_tax",
]);

/** Knowledge write tools: a proposal lands in the review queue. */
const KNOWLEDGE_WRITES: ReadonlySet<string> = new Set(["propose_page", "propose_edit"]);

/**
 * Tools that make a file in the chat's workspace, which Artifacts lists.
 * `compute_run` (SBX-19) saves each `out/` file through `write_artifact`, so a
 * run that wrote a file changes the list (task 3983).
 */
const ARTIFACT_WRITES: ReadonlySet<string> = new Set([
  "write_artifact", "make_document", "make_report", "package_artifacts", "compute_run",
]);

/**
 * The studio pack's write tools (`studio_tools.py`, the `studio` pack): they
 * save and publish packages and skills, which the Studio library lists. The
 * three record writes (STU-B2c-2b) add, change and delete a record of an app
 * when a resend runs the approved change, so an open app re-reads. A first
 * call only asks, and its re-read finds nothing new. The delete of a package
 * (STU-A5c-2) takes an app out of the library, so the library re-reads. The
 * ask, the approve and the reject of an approval for the org (STU-J2b-3a)
 * change the review state of a version, so the library re-reads. The
 * two workflow writes (STB-6b, the `studio-workflows` pack) publish, roll back,
 * pause and turn on a workflow of the Studio library, so the library re-reads.
 * The four workflow writes of PAR-8a (run, save, build, module) do the same.
 * The five Custom Apps writes of PAR-9 (the `studio-apps` pack) change an app
 * of the Apps view of the library, so the library re-reads.
 * The view tool (STU-AF10b-3, the `studio-views` pack) saves, shares and deletes a
 * saved view of an app. One tool has one name, so its list op fires the refresh too.
 * The version tool (BRAIN-F1, the `studio-history` pack) restores the draft, and the same is true of it.
 * The read tools (draft, validate, patch, outline, plan, describe, list_actions,
 * package_get, record_list, skill_list, interview, workflow_read,
 * list_approvals) change nothing stored.
 */
const STUDIO_WRITES: ReadonlySet<string> = new Set([
  "studio_save", "studio_publish", "studio_delete_package", "studio_create_from_template", "studio_skill_save",
  "studio_skill_state", "studio_record_create", "studio_record_update", "studio_record_delete",
  "studio_request_approval", "studio_approve", "studio_reject",
  "studio_workflow_publish", "studio_workflow_live",
  // PAR-8a: a run, a make, a rename, a copy, a delete, a change of the draft and a
  // code module change what the Workflows view of the library shows.
  "studio_workflow_run", "studio_workflow_save", "studio_workflow_build", "studio_workflow_module",
  // PAR-9 (task 3950): a rename, a copy, a pin, a file, a publish, a share and a stored
  // value change what the Apps view of the library shows.
  "custom_app_save", "custom_app_files", "custom_app_publish", "custom_app_share", "custom_app_data",
  // STU-AF10b-3: studio_view_manage saves, shares and deletes a saved view (the `studio-views` pack).
  "studio_view_manage",
  // BRAIN-F1: an approved restore of studio_revisions changes the draft (the `studio-history` pack).
  "studio_revisions",
  // STU-MCP S5: an approved restore of studio_backups changes the live app and the draft (the same pack).
  "studio_backups",
]);

/**
 * The record writes of the studio pack (STU-B2c-2b). Each one ends a request of
 * the approval store: an ask opens one, and a resend spends one. The cards of
 * the chat (`components/studio/StudioToolCards.tsx`) and the list of
 * Integrations read those requests under `APP_REQUESTS_KEY`.
 */
export const STUDIO_RECORD_WRITES: ReadonlySet<string> = new Set([
  "studio_record_create", "studio_record_update", "studio_record_delete",
]);

/** The saves that can change the connections of a draft (STU-I8d). */
const CONNECT_WRITES: ReadonlySet<string> = new Set(["studio_save", "studio_create_from_template", "studio_revisions", "studio_backups"]);
/** The cache prefix of `connectionsKey` (`lib/studio/connect.ts`). A test holds the two equal. */
export const CONNECTIONS_KEY_PREFIX = "studio/connections/";

/** The assistant profile tools write the settings page, which no live app shows. */
const PROFILE_WRITES = /^profile_/;

/**
 * Projects, My Tasks and Calendar are ONE task store (D52, D53, D54). A write
 * to it changes all three, so each of them re-reads.
 */
const TASK_STORE: readonly LiveApp[] = ["projects", "tasks", "calendar"];

/** The apps one tool call changes, or an empty list for a read. */
export function appsForWrite(toolName: string): LiveApp[] {
  const bare = bareToolName(toolName);
  if (!bare) return [];
  if (EMAIL_WRITES.has(bare)) return ["email"];
  if (CRM_WRITES.has(bare)) return ["crm"];
  if (KNOWLEDGE_WRITES.has(bare)) return ["knowledge"];
  if (ARTIFACT_WRITES.has(bare)) return ["artifacts"];
  if (STUDIO_WRITES.has(bare)) return ["studio"];
  if (PROFILE_WRITES.test(bare)) return [];
  if (placementOf(bare) === "write") return [...TASK_STORE];
  return [];
}

/** Every app that some tool writes to. The fence walks this. */
export const APPS_WITH_WRITE_TOOLS: readonly LiveApp[] = [
  "projects", "tasks", "calendar", "email", "crm", "knowledge", "artifacts", "studio",
];

// ── The announcement ────────────────────────────────────────────────────────

/** Raise the event for one finished write. Returns the apps it named. */
export function announceAssistantWrite(toolName: string): LiveApp[] {
  // NDG-6: the member paused or resumed the nudges in the chat, so the chat
  // header reads the pause again. It changes no app.
  if (bareToolName(toolName) === "pause_nudges") invalidate(PAUSE_PATH);
  // WN-3: the settings and the linked phones of Settings → Notifications.
  if (bareToolName(toolName) === "reach_set_preferences") linkChanged();
  // WN-6: an admin invited members to WhatsApp, on the Members tab of Organisation.
  if (bareToolName(toolName) === "invite_to_whatsapp") invalidate(TEAM_PATH);
  const apps = appsForWrite(toolName);
  if (apps.length === 0) return apps;
  // STU-B2c-2c: a record write of Mira changes a request of the approval store.
  // A saved resend spends it, so drop the cached reads of the requests. Each
  // card in the chat then reads its request again and shows Done with no
  // control, and the list of Integrations drops the request.
  if (STUDIO_RECORD_WRITES.has(bareToolName(toolName))) {
    invalidate(APP_REQUESTS_KEY);
    // STU-F5a: the write changed the records of a package. Drop the reads of
    // every live door, so a records card in the chat and an open app page
    // read the records again. The tool end names no package, so all go.
    invalidate(isLiveDoorKey);
  }
  // STU-I8d: a save changes the connections that the draft names. Drop the reads of the connections of
  // every package, so a Connect card in the chat and the IDE read them again.
  if (CONNECT_WRITES.has(bareToolName(toolName))) invalidate(CONNECTIONS_KEY_PREFIX);
  // A publish of Mira makes a new version. Drop the package read of each app page, so an open page
  // reads the live version again and draws its new screen. The tool end names no package, so all go.
  if (bareToolName(toolName) === "studio_publish") invalidate(APP_PAGE_KEY_PREFIX);
  // STU-MCP S5: a restore of Mira changes the live version and the records, as `onBackupBack` of the
  // build page. So an open app page and a records card read both again.
  if (bareToolName(toolName) === "studio_backups") {
    invalidate(APP_PAGE_KEY_PREFIX);
    invalidate(isLiveDoorKey);
  }
  // CRM-SET SET-2 (task 6265): a setup that Mira applied ends the start panel of the empty CRM,
  // for this member, on the server. The panel must not offer the first setup again.
  if (bareToolName(toolName) === "crm_apply_setup") {
    void import("@/lib/shell/shellPrefs").then((m) => m.closeCrmStart()).catch(() => undefined);
  }
  try {
    window.dispatchEvent(new CustomEvent(ASSISTANT_WROTE_EVENT, { detail: { apps, tool: bareToolName(toolName) } }));
  } catch {
    /* a non-browser render */
  }
  return apps;
}

/** Names of the tools that started, by call id. A sub-agent end has no name. */
const started = new Map<string, string>();
const MAX_TRACKED = 500;

/** Remember what a call is, so its end can be classified. Live loop only. */
export function noteToolStart(id: string, name: string): void {
  if (!id || !name) return;
  if (started.size >= MAX_TRACKED) started.clear();
  started.set(id, name);
}

/**
 * A call ended. Announce it when it succeeded and is a write.
 * `name` is optional because `tool_end` and `sub_agent_tool_end` may omit it.
 */
export function noteToolEnd(id: string, name: string | undefined, success: boolean): LiveApp[] {
  const known = name || started.get(id) || "";
  started.delete(id);
  if (!success || !known) return [];
  return announceAssistantWrite(known);
}

/** Does this event detail name `app`? */
export function eventNamesApp(detail: unknown, app: LiveApp): boolean {
  const apps = (detail as { apps?: unknown } | null | undefined)?.apps;
  return Array.isArray(apps) && apps.includes(app);
}
