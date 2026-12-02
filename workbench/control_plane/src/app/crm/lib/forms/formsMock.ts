// ── The in-memory forms API (CRM-FORMS-UI, task 4934) ──────────────────────
//
// Implements `FormsApi` with three seeded forms. It waits 120 ms for each call,
// as a network would. A test passes `delayMs: 0` and uses `inject` to make the
// next call fail: a name clash or a refused save. Task 4933 replaces it with
// the gateway client (see `formsApi.ts`).

import type { CrmOwner } from "../filterBar";
import type { DealPipeline } from "../types";
import { FormsApiError } from "./formsApiError";
import type { FieldTarget, FormDef, FormDraft, FormField, FormStatus, FormsApi, FormsLists, MappableField } from "./types";

export const PIPELINES: DealPipeline[] = [
  {
    id: "pl-sales",
    name: "Sales pipeline",
    is_default: true,
    position: 0,
    kind: "deal",
    stages: [
      { id: "st-new", name: "New enquiry", position: 0, type: "open", probability: 10 },
      { id: "st-qual", name: "Qualified", position: 1, type: "ongoing", probability: 30 },
      { id: "st-prop", name: "Proposal sent", position: 2, type: "ongoing", probability: 60 },
      { id: "st-won", name: "Won", position: 3, type: "won", probability: 100 },
    ],
  },
  {
    id: "pl-ent",
    name: "Enterprise",
    is_default: false,
    position: 1,
    kind: "deal",
    stages: [
      { id: "en-intro", name: "Intro call", position: 0, type: "open", probability: 5 },
      { id: "en-eval", name: "Evaluation", position: 1, type: "ongoing", probability: 40 },
      { id: "en-won", name: "Won", position: 2, type: "won", probability: 100 },
    ],
  },
];

export const OWNERS: CrmOwner[] = [
  { email: "asha@example.com", name: "Asha Rao", member: true },
  { email: "dev@example.com", name: "Dev Menon", member: true },
  { email: "isha@example.com", name: "Isha Nair", member: true },
];

const EMAIL: MappableField["kinds"] = ["email", "text"];
const PHONE: MappableField["kinds"] = ["phone", "text", "number"];

function mappable(
  entity: FieldTarget["entity"],
  field: string,
  label: string,
  kinds: MappableField["kinds"],
  required_by_crm = false,
  custom = false,
): MappableField {
  return { target: { entity, field, custom }, label, kinds, required_by_crm };
}

export const MAPPABLE: MappableField[] = [
  mappable("lead", "first_name", "First name", ["text"]),
  mappable("lead", "last_name", "Last name", ["text"], true),
  mappable("lead", "email", "Email", EMAIL),
  mappable("lead", "phone", "Phone", PHONE),
  mappable("lead", "company", "Company", ["text"]),
  mappable("lead", "source", "Source", ["text", "select"]),
  mappable("lead", "description", "Description", ["textarea", "text"]),
  mappable("lead", "cf_budget", "Budget (custom)", ["number", "select"], false, true),
  mappable("contact", "first_name", "First name", ["text"]),
  mappable("contact", "last_name", "Last name", ["text"], true),
  mappable("contact", "email", "Email", EMAIL),
  mappable("contact", "phone", "Phone", PHONE),
  mappable("company", "name", "Name", ["text"], true),
  mappable("company", "website", "Website", ["text"]),
  mappable("deal", "name", "Deal name", ["text"], true),
  mappable("deal", "amount", "Amount", ["number"]),
  mappable("deal", "close_date", "Close date", ["date"]),
  mappable("deal", "cf_use_case", "Use case (custom)", ["textarea", "select", "text"], false, true),
];

function field(id: string, label: string, kind: FormField["kind"], required: boolean, maps_to: FieldTarget | null, extra: Partial<FormField> = {}): FormField {
  return { id, label, kind, required, maps_to, ...extra };
}

const T = (entity: FieldTarget["entity"], f: string, custom = false): FieldTarget => ({ entity, field: f, custom });

function seed(): FormDef[] {
  return [
    {
      id: "form-1",
      name: "Website contact form",
      status: "live",
      token: "kP3xQ9mZ7aLd2VwRtY8nB4",
      target: { kind: "lead" },
      owner_rule: { kind: "round_robin", emails: ["asha@example.com", "dev@example.com"] },
      allowed_domains: ["example.com", "*.example.com"],
      thank_you: { kind: "message", text: "Thank you. We will be in touch." },
      fields: [
        field("f1", "Your name", "text", true, T("lead", "last_name"), { placeholder: "Jane Doe" }),
        field("f2", "Work email", "email", true, T("lead", "email"), { placeholder: "jane@company.com" }),
        field("f3", "Phone", "phone", false, T("lead", "phone")),
        field("f4", "How can we help?", "textarea", false, T("lead", "description")),
      ],
      show_marketing_box: true,
      daily_cap: null,
      submissions_total: 128,
      updated_at: "2026-11-28T09:30:00Z",
    },
    {
      id: "form-2",
      name: "Demo request",
      status: "draft",
      token: "Hn6cV1sT5bWq8ZjE3dXrKy",
      target: { kind: "deal", pipeline_id: "pl-sales", stage_id: "st-new" },
      owner_rule: { kind: "member", email: "isha@example.com" },
      allowed_domains: [],
      thank_you: { kind: "redirect", url: "https://example.com/thanks" },
      fields: [
        field("f1", "Contact name", "text", true, T("contact", "last_name")),
        field("f2", "Contact email", "email", true, T("contact", "email")),
        field("f3", "Company", "text", true, T("company", "name")),
        field("f4", "Deal name", "text", true, T("deal", "name"), { placeholder: "Demo for my team" }),
        field("f5", "Team size", "select", false, null, { options: ["1 to 10", "11 to 50", "51 to 200", "More than 200"] }),
      ],
      show_marketing_box: false,
      daily_cap: 200,
      submissions_total: 0,
      updated_at: "2026-12-01T14:05:00Z",
    },
    {
      id: "form-3",
      name: "Open house sign-up",
      status: "closed",
      token: "Zc2mD8uF4hJt7SqNpV1xLa",
      target: { kind: "lead" },
      owner_rule: { kind: "member", email: "asha@example.com" },
      allowed_domains: ["events.example.org"],
      thank_you: { kind: "message", text: "See you on Saturday." },
      fields: [
        field("f1", "Name", "text", true, T("lead", "last_name")),
        field("f2", "Mobile", "phone", true, T("lead", "phone")),
        field("f3", "I will bring a guest", "checkbox", false, null),
      ],
      show_marketing_box: true,
      daily_cap: 500,
      submissions_total: 342,
      updated_at: "2026-10-12T17:45:00Z",
    },
  ];
}

export type MockFailure =
  | { on: "save"; message?: string }
  | { on: "name_clash" }
  | { on: "status"; message?: string }
  | { on: "remove"; message?: string };

export type FormsMock = FormsApi & {
  /** Make the next matching call fail, once. */
  inject(failure: MockFailure): void;
  /** The forms now held, for a test. */
  snapshot(): FormDef[];
};

export function createFormsMock(options: { delayMs?: number; now?: () => string } = {}): FormsMock {
  const delayMs = options.delayMs ?? 120;
  const now = options.now ?? (() => new Date().toISOString());
  let forms = seed();
  let next = 4;
  let failures: MockFailure[] = [];

  const wait = () => (delayMs > 0 ? new Promise<void>((r) => setTimeout(r, delayMs)) : Promise.resolve());
  const take = (on: MockFailure["on"]): MockFailure | undefined => {
    const at = failures.findIndex((f) => f.on === on);
    if (at < 0) return undefined;
    const [hit] = failures.splice(at, 1);
    return hit;
  };
  const find = (id: string): FormDef => {
    const hit = forms.find((f) => f.id === id);
    if (!hit) throw new FormsApiError("not_found", "This form does not exist any more.");
    return hit;
  };
  const clash = (name: string, except?: string) =>
    forms.some((f) => f.id !== except && f.name.trim().toLowerCase() === name.trim().toLowerCase());
  const guardSave = (draft: FormDraft, except?: string) => {
    const refused = take("save") as Extract<MockFailure, { on: "save" }> | undefined;
    if (refused) throw new FormsApiError("refused", refused.message ?? "The server refused this form.");
    if (take("name_clash") || clash(draft.name, except)) {
      throw new FormsApiError("name_clash", "A form with this name already exists. Pick another name.");
    }
  };
  const copy = <T,>(v: T): T => JSON.parse(JSON.stringify(v)) as T;

  return {
    inject: (failure) => {
      failures = [...failures, failure];
    },
    snapshot: () => copy(forms),
    async list() {
      await wait();
      return copy(forms);
    },
    async get(id) {
      await wait();
      return copy(find(id));
    },
    async create(draft) {
      await wait();
      guardSave(draft);
      const id = `form-${next++}`;
      const made: FormDef = {
        ...copy(draft),
        id,
        status: draft.status ?? "draft",
        token: `tk${String(next).padStart(2, "0")}Aa7Bb3Cc9Dd5Ee1Ff`,
        submissions_total: 0,
        updated_at: now(),
      };
      forms = [made, ...forms];
      return copy(made);
    },
    async update(id, draft) {
      await wait();
      const old = find(id);
      guardSave(draft, id);
      const updated: FormDef = { ...old, ...copy(draft), status: draft.status ?? old.status, updated_at: now() };
      forms = forms.map((f) => (f.id === id ? updated : f));
      return copy(updated);
    },
    async setStatus(id, status: FormStatus) {
      await wait();
      const old = find(id);
      const refused = take("status") as Extract<MockFailure, { on: "status" }> | undefined;
      if (refused) throw new FormsApiError("refused", refused.message ?? "The server refused this change.");
      const updated = { ...old, status, updated_at: now() };
      forms = forms.map((f) => (f.id === id ? updated : f));
      return copy(updated);
    },
    async remove(id) {
      await wait();
      find(id);
      const refused = take("remove") as Extract<MockFailure, { on: "remove" }> | undefined;
      if (refused) throw new FormsApiError("refused", refused.message ?? "The server refused this delete.");
      forms = forms.filter((f) => f.id !== id);
    },
    async lists(): Promise<FormsLists> {
      await wait();
      return copy({ pipelines: PIPELINES, owners: OWNERS, mappable: MAPPABLE });
    },
  };
}
