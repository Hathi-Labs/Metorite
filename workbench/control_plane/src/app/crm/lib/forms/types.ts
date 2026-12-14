// ── The lead capture forms contract (CRM-M10, tasks 4934 and 4942) ─────────
//
// The shapes of the member routes under `/crm/forms`, as the spec states them
// (`project-docs/specs/crm_conversational.md`, CRM-M10, "Routes"). The server
// shapes win. A change of the spec changes this file, and the compiler then
// lists each use.
//
// A form stands alone (no campaign). Its target is a Lead (default) or a Deal.
// The token of a live form is PUBLIC, not a secret.

import type { CrmOwner } from "../filterBar";
import type { DealPipeline } from "../types";
import type { FormVersion, FormVersionFull } from "./drafts";
import type { FormModuleIn } from "./moduleFromForm";

/** What a visitor types into one input. */
export type FormFieldType = "text" | "email" | "phone" | "textarea" | "select" | "checkbox" | "number" | "date" | "multiselect" | "rating";

/** WF-3d: a question shows only when the earlier question `key` holds the choice `is`. */
export type ShowIf = { key: string; is: string };

/** Where the answer of a field goes: a field of a registered target. */
export type FieldMapping = {
  target_id: string;
  /** A lead column or `custom.<key>`. For a deal: `contact.email`, `deal.custom.<key>`. */
  field_key: string;
  /** WF-2d: a column of the person that the same answer fills too, such as `contact.email`. Beside a module field only. */
  also?: string | null;
};

export type FormField = {
  /** A stable key inside the form (`studio_fields` name rule), never shown. */
  key: string;
  label: string;
  type: FormFieldType;
  required: boolean;
  placeholder?: string | null;
  /** For `select` and `multiselect`: the choices, in order. */
  options?: string[] | null;
  /** Null: the answer stays on the submission and goes to no CRM field. */
  maps_to: FieldMapping | null;
  /** WF-3d (`kit.ts`). Absent: it always shows. */
  show_if?: ShowIf | null;
};

export type OwnerRule =
  | { kind: "member"; email: string }
  | { kind: "round_robin"; emails: string[] };

export type ThankYou =
  | { kind: "message"; text: string }
  | { kind: "redirect"; url: string };

export type FormStatus = "draft" | "live" | "paused" | "closed";

export type FormLook = "clean" | "soft" | "bold" | "quiet" | "night" | "picture";
/** One question at a time, or the questions and the button in one row (WF-3e). */
export type FormLayout = "whole" | "line" | "steps";

/** The words and the look of the public page (WF-1a). No key is the plain page. */
export type FormDesign = {
  headline?: string | null;
  intro?: string | null;
  button?: string | null;
  look?: FormLook | null;
  columns?: 1 | 2 | null;
  corners?: "square" | "soft" | "round" | null;
  /** `#rrggbb`. */
  color?: string | null;
  background?: "auto" | "clear" | null;
  logo?: boolean | null;
  layout?: FormLayout | null;
  /** The id of a picture of the company (`crm_form_pictures`), for the look `picture`. */
  picture?: string | null;
  picture_alt?: string | null;
};

/**
 * The landing page of a form (WF-4, `form_landing.Landing`): its parts in the
 * order of the page. The editor of LP-1 only carries it. The server checks each
 * part, and it draws the page.
 */
export type Landing = { parts: ({ kind: string } & Record<string, unknown>)[] };

/** The thank-you mail of a form: the keys a member sends (CRM-FORMS S13d, `ConfirmationMailIn`). */
export type MailIn = {
  enabled: boolean;
  subject: string;
  body: string;
  /** The private mailbox that sends it, or null while none is chosen. */
  mailbox_account_id: string | null;
};

/** The approval of the mail, from `form_mail.approval_out`. It reads false after any change of the mail. */
export type MailApproval = { approved: boolean; approved_by: string | null; approved_at: string | null };

/** One choice of the switch question, and where its answers go (WF-2b, `form_routing.Rule`). */
export type RoutingRule = {
  choice: string;
  pipeline_id: string;
  /** The stage of a new Deal. Null for a Lead. */
  stage_id: string | null;
  /** Null: the owner rule of the form. */
  owner_rule: { kind: "member"; email: string } | null;
};

/** "Depends on an answer". "Anything else" is the form's own pipeline, stage and owner. */
export type Routing = { field_key: string; rules: RoutingRule[] };

/** The keys a member sends. */
export type FormIn = {
  name: string;
  /** A `target_id`: `lead`, `deal`, or the id of a module that the company made (WF-2c). */
  target: string;
  lead_pipeline_id: string | null;
  deal_pipeline_id: string | null;
  deal_stage_id: string | null;
  fields: FormField[];
  owner_rule: OwnerRule;
  /** https origins with no path and no wildcard. Empty: any site. */
  allowed_origins: string[];
  thank_you: ThankYou;
  show_marketing_box: boolean;
  source_tags: string[];
  daily_cap: number;
  privacy_contact: string | null;
  campaign_id: string | null;
  closes_at: string | null;
  design?: FormDesign;
  /** Null: a plain form (WF-4). The server leaves the key out while landing pages are off. */
  landing?: Landing | null;
  /** Null: one place (WF-2b). */
  routing?: Routing | null;
  /**
   * The thank-you mail. Leave it out to keep the stored block. A null clears it,
   * so the editor sends the key only when a block exists (S13b, `new_block`).
   */
  confirmation_mail?: MailIn | null;
};

/** The keys that the preview of unsaved edits reads. */
export type FormPreviewIn = Pick<FormIn, "name" | "fields" | "show_marketing_box" | "privacy_contact" | "design" | "landing">;

/** The consent texts of a form, for members only (`form_consent.wording_out`). */
export type ConsentWording = {
  version: string;
  /** "Not read by a lawyer". A visitor never sees it. */
  note: string;
  /** Null while the saved form has no privacy contact. */
  notice: string | null;
  box: string;
};

/**
 * One website that loaded the form (CRM-M10-UX-5, `form_seen.py`). Outside data:
 * anybody can claim a website. Draw it as text only. It never holds a page, because
 * the address of a page can name a visitor.
 */
export type SeenOn = { host: string; via: "script" | "iframe"; first_at: string; last_at: string };

export type Form = FormIn & {
  /** The newest website first. Empty: no website loaded it yet. */
  seen_on?: SeenOn[];
  consent_wording?: ConsentWording | null;
  /** Null while the form has no mail block. */
  confirmation_mail_approval?: MailApproval | null;
  /**
   * WF-3c: the changes of a live form that no visitor sees yet, by key. Absent while the org is off
   * `CRM_FORM_DRAFT_ORGS`. Null: none. `pending_by` and `pending_at` are the last save of them.
   */
  pending?: Partial<FormIn> | null;
  pending_by?: string | null;
  pending_at?: string | null;
  id: string;
  status: FormStatus;
  version: number;
  /** Only on a live form. */
  token?: string | null;
  submissions_total: number;
  created_by: string;
  created_at: string;
  updated_at: string;
};

/** One row of the list. */
export type FormSummary = {
  id: string;
  name: string;
  target: string;
  status: FormStatus;
  submissions_7d: number;
  submissions_total?: number;
  /** The website that loaded the form last. Outside data. */
  seen_host?: string | null;
  /** WF-3c: changes wait for Update. Absent while the org is off `CRM_FORM_DRAFT_ORGS`. */
  has_pending?: boolean;
  updated_at: string;
};

export type FormPage = { items: FormSummary[]; next_cursor: string | null };

/** One field of a target that a form field may map to. */
export type TargetField = {
  field_key: string;
  label: string;
  types: FormFieldType[];
  required: boolean;
};

/** One place that a form can send its answers to, from `GET /crm/forms/targets`. */
export type FormTargetDef = { target_id: string; label: string; fields: TargetField[] };

/** The answer of `GET /crm/forms/{id}/embed` (S6). The server builds each code. */
export type FormEmbed = {
  hosted_url: string;
  script_snippet: string;
  iframe_snippet: string;
  /** The script for a button, or a tab at the side, that opens the form (WF-3e). Absent: `form_kit` is off. */
  popup_snippet?: string;
  tab_snippet?: string;
  links: { tag: string | null; url: string }[];
  qr: { tag: string | null; svg_url: string }[];
};

/** One stored answer of a form, from `GET /crm/forms/{id}/submissions?detail=1`. */
export type Submission = {
  id: string;
  created_at: string;
  /** `created`, `linked`, `duplicate`, `retrying`, `failed` or `needs_fix`. A new word may come. */
  outcome: string;
  tag: string | null;
  utm: Record<string, unknown> | null;
  /** The lead, deal, contact or module record that the answer made or matched. A module record has the module id as its kind. */
  record: { kind: string; id: string } | null;
  /** Outside data. Draw it as text only. */
  page_url?: string | null;
  /** The answers by field key. Outside data. Draw it as text only. */
  answers?: Record<string, unknown>;
};

/** The count of the whole form, or of a range of dates, never of one page. */
export type SubmissionCounts = {
  total: number;
  /** WF-5a: the distinct deals that the answers made, and how many are won. Only while the org is on `CRM_FORM_RESULTS_ORGS`. */
  deals?: number;
  won?: number;
  by_tag: { tag: string | null; count: number; deals?: number; won?: number }[];
  /** Set when the counts are of a range: its first instant. */
  since?: string;
};

/** `can_retry`: the member may run a failed answer again (UX-1b2). Absent while the org is off `CRM_FORM_RETRY_ORGS`. */
export type SubmissionPage = { items: Submission[]; next_cursor: string | null; counts?: SubmissionCounts; can_retry?: boolean };

/** The answer of `POST /crm/forms/{id}/submissions/{id}/retry` (`routes/crm/form_again.py`). `failed`: it failed again. */
export type Retried = Pick<Submission, "id" | "outcome" | "record">;

/** The body of `POST /crm/forms/{id}/test`. */
export type FormTestBody = { fields: Record<string, unknown>; marketing?: true; draft?: true };

/** The answer of `POST /crm/forms/{id}/test` (`routes/crm/form_test.py`). Nothing was saved. */
export type FormTestResult = {
  outcome: string;
  record_kind: string | null;
  /** Set for a new lead or deal. */
  record: { values: Record<string, unknown>; owner_email: string | null } | null;
  /**
   * Where the new record lands, by name. `choice` is the answer whose rule picked it. `other` is
   * "Anything else". `gone` says that the place of the form is gone. Null with no new record.
   */
  place?: { pipeline: string | null; stage: string | null; choice: string | null; other: boolean; gone: boolean } | null;
  /** An email, `match_owner`, or null. */
  task_to: string | null;
  consent: unknown[];
  mail: unknown;
  mail_on: boolean;
  /** `open`, `draft`, `paused`, `full_today` or `door_off`. */
  door: string;
};

/** The answer of `POST /crm/forms/{id}/module` (WF-2d): the form, and the module that it feeds now. */
export type FormModuleMade = { form: Form; target: FormTargetDef };

export type FormsLists = {
  pipelines: DealPipeline[];
  /** The lead pipelines of the org. Absent in an older fixture. */
  leadPipelines?: DealPipeline[];
  owners: CrmOwner[];
  targets: FormTargetDef[];
};

/** A picture of a landing page, from `POST /crm/forms/pictures` (WF-4 LP-3). The page shows it, and it has no address. `name` is the file that a member chose. */
export type PictureMade = { id: string; width: number; height: number; bytes: number; name: string | null };

/** The API the UI uses. The gateway client implements it. */
export interface FormsApi {
  list(cursor?: string | null): Promise<FormPage>;
  get(id: string): Promise<Form>;
  create(input: FormIn): Promise<Form>;
  update(id: string, input: FormIn, version: number): Promise<Form>;
  /** Publish or resume the version that the member saw. A newer one answers 409 `version_conflict`. */
  publish(id: string, version: number): Promise<Form>;
  /** Keep changes of a live form that no visitor sees (WF-3c). `keys` is the whole draft. */
  /** `rebase` names the keys whose live change the member saw, and whose own value they keep. */
  savePending(id: string, keys: Partial<FormIn>, version: number, rebase?: string[]): Promise<Form>;
  /** Drop them. The live page does not change. */
  dropPending(id: string, version: number): Promise<Form>;
  /** Make them live. */
  updateLive(id: string, version: number): Promise<Form>;
  versions(id: string): Promise<{ items: FormVersion[] }>;
  version(id: string, number: number): Promise<FormVersionFull>;
  /** Put an old version in the draft. The live page does not change. */
  restore(id: string, number: number, version: number): Promise<Form & { missing_pictures: string[]; left_out: string[] }>;
  pause(id: string): Promise<Form>;
  close(id: string): Promise<Form>;
  rotateToken(id: string): Promise<{ token: string }>;
  /** The owner of the mailbox approves the saved text of the thank-you mail (S13b). */
  approveMail(id: string, version: number): Promise<Form>;
  remove(id: string): Promise<void>;
  /** Make a module from the questions, and send the answers there. One transaction. A CRM admin only. */
  makeModule(id: string, body: FormModuleIn): Promise<FormModuleMade>;
  embed(id: string): Promise<FormEmbed>;
  /** The page of unsaved edits, as HTML. Show it in a sandboxed frame only. */
  preview(input: FormPreviewIn, signal?: AbortSignal): Promise<string>;
  /** Keep one picture for a landing page. `data` is the file as base64, and `name` its file name. */
  picture(data: string, name: string): Promise<PictureMade>;
  /** The file name of each picture that the company holds. One that is gone is absent. */
  pictureNames(ids: string[]): Promise<{ items: { id: string; name: string | null }[] }>;
  /** One page of the answers, newest first, with the counts of the whole form. */
  /** `failed`: the failed answers only. `since`: the first day of a range, `YYYY-MM-DD` in UTC. Empty: each answer. */
  submissions(id: string, cursor?: string | null, failed?: boolean, since?: string): Promise<SubmissionPage>;
  /** Run one failed answer again. A CRM admin only. */
  retrySubmission(id: string, submissionId: string): Promise<Retried>;
  /** Run the write of a real answer and keep nothing. A CRM admin only. */
  test(id: string, body: FormTestBody): Promise<FormTestResult>;
  /** The BFF address of the QR image of one source tag. */
  qrUrl(id: string, tag: string | null): string;
  lists(): Promise<FormsLists>;
}

/** The messages between the hosted page and the embed script. Both sides check `event.origin`. */
export type EmbedMessage = { type: "form:resize"; token: string; height: number } | { type: "form:done"; token: string; height: number };
