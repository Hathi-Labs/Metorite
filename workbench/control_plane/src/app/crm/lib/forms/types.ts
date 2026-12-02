// ── The lead capture forms contract (CRM-FORMS-UI, task 4934) ─────
//
// The shape that the Forms section, the Embed tab and the embed script share.
// The backend (task 4933, lane gcp-quota) owns the real API. Until it lands,
// the UI talks to `FormsApi` through a mock (`formsMock.ts`). When the spec of
// 4933 names other fields, this file changes and the compiler lists each use.
//
// A form stands alone (no campaign). Its target is a Lead (default) or a Deal.
// The token in an embed snippet is PUBLIC, not a secret: the limits are the
// rate limit, a honeypot, a minimum fill time and a daily cap (spec CRM-M10).

import type { CrmOwner } from "../filterBar";
import type { DealPipeline } from "../types";

/** What a visitor types into one input. */
export type FormFieldKind = "text" | "email" | "phone" | "textarea" | "select" | "checkbox" | "number" | "date";

/** Where the answer of a field goes in the CRM. `custom` is a `crm_field_defs` field. */
export type FieldTarget = {
  entity: "lead" | "contact" | "company" | "deal";
  /** The API name of the field. */
  field: string;
  custom: boolean;
};

export type FormField = {
  /** A stable id inside the form, never shown. */
  id: string;
  label: string;
  kind: FormFieldKind;
  required: boolean;
  placeholder?: string;
  /** For `select`: the choices, in order. */
  options?: string[];
  /** Null: the answer is kept on the submission and goes to no CRM field. */
  maps_to: FieldTarget | null;
};

export type FormTarget =
  | { kind: "lead" }
  | { kind: "deal"; pipeline_id: string; stage_id: string };

export type OwnerRule =
  | { kind: "member"; email: string }
  | { kind: "round_robin"; emails: string[] };

export type ThankYou =
  | { kind: "message"; text: string }
  | { kind: "redirect"; url: string };

export type FormStatus = "draft" | "live" | "closed";

export type FormDef = {
  id: string;
  name: string;
  status: FormStatus;
  /** The public token of the embed snippet. Not a secret. */
  token: string;
  target: FormTarget;
  owner_rule: OwnerRule;
  /** Hosts that may frame the form. Empty: any. A host has no scheme and no path. */
  allowed_domains: string[];
  thank_you: ThankYou;
  fields: FormField[];
  /** The notice under the form and the unticked marketing box (CRM-M11). Text comes from the server. */
  show_marketing_box: boolean;
  /** Submissions that one form takes in a day. Null: the server default. */
  daily_cap: number | null;
  submissions_total: number;
  updated_at: string;
};

/** A new form, before the server gives it an id and a token. */
export type FormDraft = Omit<FormDef, "id" | "token" | "submissions_total" | "updated_at" | "status"> & { status?: FormStatus };

/** One CRM field that a form field may map to (standard or custom). */
export type MappableField = {
  target: FieldTarget;
  label: string;
  /** The form field kinds that fit this CRM field. */
  kinds: FormFieldKind[];
  required_by_crm: boolean;
};

export type FormsLists = {
  pipelines: DealPipeline[];
  owners: CrmOwner[];
  mappable: MappableField[];
};

/** The API the UI uses. The mock and the gateway client both implement it. */
export interface FormsApi {
  list(): Promise<FormDef[]>;
  get(id: string): Promise<FormDef>;
  create(draft: FormDraft): Promise<FormDef>;
  update(id: string, draft: FormDraft): Promise<FormDef>;
  setStatus(id: string, status: FormStatus): Promise<FormDef>;
  remove(id: string): Promise<void>;
  lists(): Promise<FormsLists>;
}

/** The public host of the hosted form page and of the embed script. Brand and environment decide it. */
export type FormsHost = {
  /** The origin, with the scheme and no trailing slash: "https://forms.aroh.example". */
  origin: string;
  /** The path of the embed script on that origin: "/embed/form.js". */
  script_path: string;
  /** The path prefix of a hosted form page: "/f". The page is `${origin}${page_path}/${token}`. */
  page_path: string;
};

/** Source tags that the embed passes to the hosted page. */
export const EMBED_PASS_PARAMS = ["page", "ref", "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content"] as const;
export type EmbedPassParam = (typeof EMBED_PASS_PARAMS)[number];

/** The messages between the hosted page and the embed script. Both sides check `event.origin`. */
export type EmbedMessage = { type: "form:resize"; token: string; height: number } | { type: "form:done"; token: string };
