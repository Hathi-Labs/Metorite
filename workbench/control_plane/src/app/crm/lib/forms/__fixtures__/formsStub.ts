// ── The contract stub of the forms routes (CRM-M10, task 4942) ─────────────
//
// TEST AND RIG USE ONLY. No file of the app imports it (`forms.test.ts` holds
// that). It answers the member routes with the shapes and the error codes of
// `project-docs/specs/crm_conversational.md` CRM-M10. The real gateway client
// runs against it through `stub.fetch`, and the browser rig calls `handle`.
// It holds only what the builder needs. It is no second server.

import type {
  ConsentWording,
  Form,
  FormEmbed,
  FormIn,
  FormPreviewIn,
  FormStatus,
  FormSummary,
  FormTargetDef,
  FormTestBody,
  FormTestResult,
  Submission,
} from "../types";
import type { FormVersion } from "../drafts";
import type { FormModuleIn } from "../moduleFromForm";
import type { DealPipeline } from "../../types";
import type { CrmOwner } from "../../filterBar";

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
      { id: "st-won", name: "Won", position: 2, type: "won", probability: 100 },
    ],
  },
  {
    id: "pl-ent",
    name: "Enterprise",
    is_default: false,
    position: 1,
    kind: "deal",
    stages: [{ id: "en-intro", name: "Intro call", position: 0, type: "open", probability: 5 }],
  },
];

export const LEAD_PIPELINES: DealPipeline[] = [
  {
    id: "lp-web",
    name: "Web leads",
    is_default: true,
    position: 0,
    kind: "lead",
    stages: [{ id: "ls-new", name: "New", position: 0, type: "open", probability: 0 }],
  },
  {
    id: "lp-fair",
    name: "Trade fair",
    is_default: false,
    position: 1,
    kind: "lead",
    stages: [{ id: "lf-new", name: "Met", position: 0, type: "open", probability: 0 }],
  },
];

export const OWNERS: CrmOwner[] = [
  { email: "asha@example.com", name: "Asha Rao", member: true },
  { email: "dev@example.com", name: "Dev Menon", member: true },
  { email: "isha@example.com", name: "Isha Nair", member: true },
];

/** The templates of `form_consent.WORDINGS`. `serverParity.test.ts` holds them equal. */
export const WORDING = {
  version: "v1",
  note: "Not read by a lawyer",
  notice:
    "{org} uses your name, email and phone to answer this request. We keep them in our customer records. To see, correct or delete them, write to {contact}. You can also complain to the Data Protection Board of India.",
  box: "Send me news and offers from {org} by email. I can stop them at any time with the link in each email.",
};
export const ORG_NAME = "Example Company";
/** `form_consent.EMAIL_RE`. */
export const CONTACT_PATTERN = /^[^@\s]{1,64}@[^@\s]{1,253}\.[^@\s.]{2,63}$/;

/** `form_consent.wording_out`. */
export function wordingOf(contact: string | null): ConsentWording {
  const who = (contact ?? "").trim();
  const fill = (t: string) => t.replace("{org}", ORG_NAME).replace("{contact}", who);
  return { version: WORDING.version, note: WORDING.note, notice: who ? fill(WORDING.notice) : null, box: fill(WORDING.box) };
}

type Types = FormTargetDef["fields"][number]["types"];
const f = (field_key: string, label: string, types: Types, required = false) => ({ field_key, label, types, required });
const EMAIL: Types = ["email"];
const PHONE: Types = ["phone"];

export const TARGETS: FormTargetDef[] = [
  {
    target_id: "lead",
    label: "Lead",
    fields: [
      f("first_name", "First name", ["text", "select"]),
      f("last_name", "Last name", ["text", "select"]),
      f("email", "Email", EMAIL),
      f("phone", "Phone", PHONE),
      f("organization_name", "Company", ["text", "select"]),
      f("description", "Description", ["textarea", "text", "multiselect"]),
      f("custom.budget", "Budget (custom)", ["number", "select", "rating"]),
    ],
  },
  {
    target_id: "deal",
    label: "Deal",
    fields: [
      f("contact.first_name", "First name", ["text", "select"], true),
      f("contact.last_name", "Last name", ["text", "select"]),
      f("contact.email", "Email", EMAIL),
      f("contact.phone", "Phone", PHONE),
      f("company.name", "Name", ["text", "select"]),
      f("deal.name", "Deal name", ["text", "select"]),
      f("deal.amount", "Amount", ["number"]),
      f("deal.custom.use_case", "Use case (custom)", ["textarea", "select", "text"]),
    ],
  },
];

const HOST = "https://forms.example.test";

const base: FormIn = {
  name: "",
  target: "lead",
  lead_pipeline_id: null,
  deal_pipeline_id: null,
  deal_stage_id: null,
  fields: [],
  owner_rule: { kind: "member", email: OWNERS[0].email },
  allowed_origins: [],
  thank_you: { kind: "message", text: "Thank you. We will be in touch." },
  show_marketing_box: true,
  source_tags: [],
  daily_cap: 500,
  privacy_contact: null,
  campaign_id: null,
  closes_at: null,
  design: {},
};

function seedForm(id: string, status: FormStatus, patch: Partial<FormIn>, total: number): Form {
  return {
    ...base,
    ...patch,
    id,
    status,
    version: 1,
    token: status === "live" ? `demo_${id.replace(/-/g, "_")}` : null,
    submissions_total: total,
    created_by: OWNERS[0].email,
    created_at: "2026-11-01T09:00:00Z",
    updated_at: "2026-11-28T09:30:00Z",
  };
}

const map = (target_id: string, field_key: string) => ({ target_id, field_key });

export function seedForms(): Form[] {
  const contact = [
    { key: "f1", label: "Your name", type: "text" as const, required: true, placeholder: "Jane Doe", maps_to: map("lead", "last_name") },
    { key: "f2", label: "Work email", type: "email" as const, required: true, maps_to: map("lead", "email") },
    { key: "f3", label: "How can we help?", type: "textarea" as const, required: false, maps_to: map("lead", "description") },
  ];
  return [
    seedForm("form-live", "live", {
      name: "Website contact form",
      fields: contact,
      owner_rule: { kind: "round_robin", emails: [OWNERS[0].email, OWNERS[1].email] },
      allowed_origins: ["https://www.shop.example"],
      source_tags: ["website", "poster"],
      privacy_contact: "privacy@example.com",
    }, 128),
    seedForm("form-draft", "draft", {
      name: "Demo request",
      target: "deal",
      deal_pipeline_id: "pl-sales",
      deal_stage_id: "st-new",
      fields: [
        { key: "f1", label: "Contact name", type: "text", required: true, maps_to: map("deal", "contact.last_name") },
        { key: "f2", label: "Company", type: "text", required: true, maps_to: map("deal", "company.name") },
        { key: "f3", label: "Deal name", type: "text", required: true, maps_to: map("deal", "deal.name") },
        { key: "f4", label: "Team size", type: "select", required: false, options: ["1 to 10", "11 to 50"], maps_to: null },
      ],
    }, 0),
    seedForm("form-paused", "paused", { name: "Newsletter sign-up", fields: contact.slice(0, 2) }, 57),
    seedForm("form-closed", "closed", { name: "Open house sign-up", fields: contact.slice(0, 2) }, 342),
  ];
}

/** `FORM_KEYS` of `routes/crm/forms.py`, as far as the stub keeps them. */
const FORM_KEYS = ["name", "target", "lead_pipeline_id", "deal_pipeline_id", "deal_stage_id", "fields", "owner_rule", "allowed_origins", "thank_you", "show_marketing_box", "source_tags", "daily_cap", "privacy_contact", "campaign_id", "closes_at", "design", "landing", "routing", "confirmation_mail"];

export type StubReply = { status: number; contentType: string; body: string };
export type StubOptions = {
  forms?: Form[];
  /** False: publish, pause, close and rotate answer 403 `not_crm_admin`. */
  admin?: boolean;
  /** True: each write answers 409 `mirror_mode_create`. */
  mirror?: boolean;
  /** The page size of the list. */
  pageSize?: number;
  /** True: a change of the thank-you mail answers 409 `mail_off` (S13b, `CRM_FORMS_MAIL_ORGS`). */
  mailOff?: boolean;
  /** The mailbox ids that the signed-in member owns. Default: `MY_MAILBOXES`. */
  myMailboxes?: string[];
  /** The answers of each form id. Newest first. */
  submissions?: Record<string, Submission[]>;
  /** True: the org is on `CRM_FORM_RETRY_ORGS` (UX-1b2). */
  canRetry?: boolean;
  /** True: an answer that runs again fails again. */
  retryFails?: boolean;
  /** False: the org has no lead pipeline. */
  leadPipelines?: boolean;
  /** True: the org is on `CRM_FORM_DRAFT_ORGS`, so a live form keeps its changes in `pending` (WF-3c). */
  drafts?: boolean;
  /** The modules that the company made. `POST /forms/{id}/module` adds one (WF-2d). */
  modules?: FormTargetDef[];
};

/** The mailboxes of the signed-in member in the tests (the Email app lists them). */
export const MY_MAILBOXES = ["mb-1", "mb-2"];
/** `form_mail.mail_hash` is not rebuilt here. The stub keeps the four keys that the approval covers. */
const MAIL_KEYS = ["enabled", "subject", "body", "mailbox_account_id"] as const;

const json = (status: number, value: unknown): StubReply => ({ status, contentType: "application/json", body: JSON.stringify(value) });
const refuse = (status: number, code: string, extra: Record<string, unknown> = {}) =>
  json(status, { detail: { code, ...extra } });
const NOT_FOUND = () => json(404, { detail: "Not found" });
const copy = <T,>(v: T): T => JSON.parse(JSON.stringify(v)) as T;
const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

/** The 422 of a save, or null. */
function check(input: FormIn, modules: readonly FormTargetDef[]): StubReply | null {
  const target = [...TARGETS, ...modules].find((t) => t.target_id === input.target);
  if (!target) return refuse(422, "unknown_target");
  if (!input.fields.length || input.fields.some((x) => !x.label || !/^[a-z][a-z0-9_]{0,47}$/.test(x.key))) {
    return refuse(422, "invalid_field_spec", { problems: [{ message: "Each field needs a key and a label." }] });
  }
  if (input.fields.some((x) => x.maps_to && !target.fields.some((t) => t.field_key === x.maps_to?.field_key))) {
    return refuse(422, "unknown_field_key");
  }
  if (input.target === "deal") {
    const pipeline = PIPELINES.find((p) => p.id === input.deal_pipeline_id);
    if (!pipeline) return refuse(422, "pipeline_not_found");
    if (!pipeline.stages.some((s) => s.id === input.deal_stage_id)) return refuse(422, "stage_not_in_pipeline");
  }
  if (input.lead_pipeline_id && !LEAD_PIPELINES.some((p) => p.id === input.lead_pipeline_id)) {
    return refuse(422, "pipeline_not_found");
  }
  if (input.allowed_origins.some((o) => !/^https:\/\/[^/*\s]+$/.test(o))) return refuse(422, "bad_origin");
  if (input.thank_you.kind === "redirect" && !input.thank_you.url.startsWith("https://")) return refuse(422, "bad_redirect");
  const emails = input.owner_rule.kind === "member" ? [input.owner_rule.email] : input.owner_rule.emails;
  if (emails.some((e) => !OWNERS.some((o) => o.email === e))) return refuse(422, "owner_not_member");
  const contact = input.privacy_contact?.trim();
  if (contact && (contact.length > 254 || !CONTACT_PATTERN.test(contact))) return refuse(422, "privacy_contact_required");
  return null;
}

export function createFormsStub(options: StubOptions = {}) {
  const forms: Form[] = options.forms ?? seedForms();
  const modules: FormTargetDef[] = [...(options.modules ?? [])];
  const admin = options.admin ?? true;
  const pageSize = options.pageSize ?? 50;
  const calls: { method: string; path: string; body: unknown }[] = [];
  let next = 1;
  let rotations = 0;
  const now = () => new Date().toISOString();
  const tokenOf = (id: string) => `demo_form_${id.replace(/-/g, "_")}`;

  // WF-3c: the draft of each live form, with the live value of each key when it went in, and the old versions.
  type Keys = Record<string, unknown>;
  const waits = new Map<string, { values: Keys; base: Keys; by: string; at: string }>();
  const versions = new Map<string, (FormVersion & { content: Keys })[]>();
  const contentOf = (x: Form): Keys => copy(Object.fromEntries(FORM_KEYS.map((k) => [k, (x as Keys)[k] ?? null])));
  const same = (a: unknown, b: unknown) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);
  function hold(x: Form, keys: Keys, fresh = false, rebase: string[] = []): void {
    const live = contentOf(x);
    const was = fresh ? undefined : waits.get(x.id);
    const values = Object.fromEntries(Object.entries(keys).filter(([k, v]) => !same(v, live[k])));
    const base = Object.fromEntries(Object.keys(values).map((k) => [k, was && k in was.values && !rebase.includes(k) ? was.base[k] : live[k]]));
    if (Object.keys(values).length) waits.set(x.id, { values: copy(values), base, by: OWNERS[0].email, at: now() });
    else waits.delete(x.id);
    Object.assign(x, { version: x.version + 1, updated_at: now() });
  }
  function keep(x: Form, by: string | null): void {
    const all = versions.get(x.id) ?? [];
    const content = contentOf(x);
    if (all[0] && same(all[0].content, content)) return;
    const changed = all[0] ? FORM_KEYS.filter((k) => !same(content[k], all[0].content[k])) : null;
    versions.set(x.id, [{ number: (all[0]?.number ?? 0) + 1, by, at: now(), live: false, changed, content }, ...all]);
  }
  /** The routes of `routes/crm/form_versions.py`, or null for another path. */
  function draftRoute(method: string, url: URL, p: string, body: unknown): StubReply | null {
    const hit = /^\/forms\/([^/]+)\/(pending|update|versions)(?:\/(\d+)(\/restore)?)?$/.exec(p);
    if (!hit || !options.drafts) return null;
    const x = forms.find((f) => f.id === decodeURIComponent(hit[1]));
    if (!x) return NOT_FOUND();
    const all = versions.get(x.id) ?? [];
    const one = all.find((v) => v.number === Number(hit[3]));
    const row = (v: FormVersion & { content: Keys }) => ({ number: v.number, by: v.by, at: v.at, changed: v.changed, live: same(v.content, contentOf(x)) });
    if (method === "GET") {
      if (!hit[3]) return json(200, { items: all.map(row) });
      return one ? json(200, { ...row(one), content: one.content, missing_pictures: [] }) : refuse(409, "version_gone");
    }
    if (!admin) return refuse(403, "not_crm_admin");
    const { version, rebase, ...keys } = (body ?? { version: Number(url.searchParams.get("version")) }) as Keys;
    if (version !== x.version) return refuse(409, "version_conflict", { version: x.version });
    if (method === "DELETE") {
      hold(x, {});
      return answer(200, x);
    }
    if (x.status !== "live" && x.status !== "paused") return refuse(409, x.status === "closed" ? "form_closed" : "form_not_live");
    if (hit[2] === "pending") {
      const bad = check({ ...x, ...(keys as Partial<FormIn>) }, modules);
      if (bad) return bad;
      hold(x, keys, false, rebase as string[] | undefined);
      return answer(200, x);
    }
    if (hit[2] === "versions") {
      if (!one) return refuse(409, "version_gone");
      hold(x, one.content, true);
      return json(200, { ...(JSON.parse(answer(200, x).body) as Form), missing_pictures: [], left_out: [] });
    }
    const held = waits.get(x.id);
    if (!held) return refuse(409, "nothing_pending");
    const since = Object.keys(held.values).filter((k) => !same(held.base[k], contentOf(x)[k]) && !same(held.values[k], contentOf(x)[k]));
    if (since.length) return refuse(409, "live_changed", { keys: since });
    if (!{ ...x, ...(held.values as Partial<FormIn>) }.privacy_contact?.trim()) return refuse(422, "privacy_contact_required");
    keep(x, null);
    Object.assign(x, copy(held.values), { version: x.version + 1, updated_at: now() });
    waits.delete(x.id);
    keep(x, OWNERS[0].email);
    return answer(200, x);
  }
  const pendingOf = (x: Form) => {
    const held = waits.get(x.id);
    return options.drafts ? { pending: held?.values ?? null, pending_by: held?.by ?? null, pending_at: held?.at ?? null } : {};
  };

  /** One `Form` answer: each carries `consent_wording`. */
  const answer = (status: number, x: Form) =>
    json(status, { ...x, ...pendingOf(x), confirmation_mail: x.confirmation_mail ?? null, confirmation_mail_approval: approvalOf(x), consent_wording: wordingOf(x.privacy_contact) });

  // `form_mail.approval_out`: the approval stands only while the text of now is the approved text.
  const approved = new Map<string, { by: string; at: string; mail: string }>();
  const mailKey = (m: Form["confirmation_mail"]) => JSON.stringify(m ? MAIL_KEYS.map((k) => m[k] ?? null) : null);
  const approvalOf = (x: Form) => {
    const hit = approved.get(x.id);
    if (!x.confirmation_mail) return null;
    const ok = !!hit && hit.mail === mailKey(x.confirmation_mail);
    return { approved: ok, approved_by: ok ? hit.by : null, approved_at: ok ? hit.at : null };
  };
  const myMailboxes = options.myMailboxes ?? MY_MAILBOXES;

  const summary = (x: Form): FormSummary => ({
    id: x.id,
    name: x.name,
    target: x.target,
    status: x.status,
    submissions_7d: Math.min(x.submissions_total, 12),
    submissions_total: x.submissions_total,
    seen_host: x.seen_on?.[0]?.host ?? null,
    ...(options.drafts ? { has_pending: waits.has(x.id) } : {}),
    updated_at: x.updated_at,
  });

  /** The shape of `GET /crm/forms/{id}/embed` of S6 (`routes/crm/form_embed.py`). */
  function embedOf(x: Form): FormEmbed {
    const token = x.token ?? tokenOf(x.id);
    const url = `${HOST}/f/${token}`;
    const tags: (string | null)[] = [null, ...x.source_tags];
    const withTag = (tag: string | null) => (tag ? `${url}?tag=${tag}` : url);
    return {
      hosted_url: url,
      script_snippet: `<script src="${HOST}/f/embed.js" data-form="${esc(token)}" async></script>`,
      ...Object.fromEntries((["popup", "tab"] as const).map((show) => [`${show}_snippet`, `<script src="${HOST}/f/embed.js" data-form="${esc(token)}" data-show="${show}" data-title="${esc(x.design?.headline || x.name)}" async></script>`])),
      iframe_snippet: `<iframe src="${url}" title="${esc(x.design?.headline || x.name)}" width="100%" height="640" style="border:0" loading="lazy"></iframe>`,
      links: tags.map((tag) => ({ tag, url: withTag(tag) })),
      qr: tags.map((tag) => ({ tag, svg_url: `/crm/forms/${x.id}/qr.svg${tag ? `?tag=${tag}` : ""}` })),
    };
  }

  /** The shape of `POST /crm/forms/{id}/test` (`routes/crm/form_test.py`). It keeps nothing. */
  function testOf(x: Form, body: FormTestBody): StubReply {
    if (!admin) return refuse(403, "not_crm_admin");
    if (x.status === "closed") return refuse(409, "form_closed");
    const given = body?.fields ?? {};
    const missing = x.fields.filter((f) => f.required && !String(given[f.key] ?? "").trim());
    if (missing.length) {
      return json(400, {
        detail: { code: "invalid", message: "Some answers are not valid.", fields: Object.fromEntries(missing.map((f) => [f.key, "This answer is needed."])) },
      });
    }
    const name = String(given.f1 ?? "").trim();
    const door = x.status === "live" ? "open" : x.status === "paused" ? "paused" : "draft";
    const result: FormTestResult = {
      outcome: "created",
      record_kind: x.target,
      record: { values: x.target === "deal" ? { name } : { lead_name: name, last_name: name }, owner_email: OWNERS[0].email },
      task_to: OWNERS[0].email,
      consent: [],
      mail: null,
      mail_on: false,
      door,
    };
    return json(200, result);
  }

  /** The shape of `POST /crm/forms/{id}/module` (`routes/crm/form_new_module.py`, WF-2d). */
  function moduleOf(x: Form, body: FormModuleIn): StubReply {
    if (body.version !== x.version) return refuse(409, "version_conflict", { message: "Someone changed this form. Load it again, then save.", version: x.version });
    if (modules.some((m) => m.label.toLowerCase() === body.name.toLowerCase())) {
      return refuse(409, "module_name_taken", { message: "Your CRM has a list with this name. Pick another name.", field: "name" });
    }
    const id = `m_${String(modules.length + 1).padStart(12, "0")}`;
    const questions = body.changes?.fields ?? x.fields;
    const key = (label: string) => label.toLowerCase().replace(/[^a-z0-9]+/g, "_");
    const target: FormTargetDef = {
      target_id: id,
      label: body.name,
      fields: [
        f("module.name", "Name", ["text", "select"]),
        f("module.stage", "Stage", ["select"]),
        ...body.fields.map((p) => {
          const kind = questions.find((q) => q.key === p.question)!.type;
          return f(`module.${key(p.label)}`, p.label, kind === "text" || kind === "select" ? ["text", "select"] : [kind]);
        }),
        f("contact.last_name", "Last name", ["text", "select"]),
        f("contact.email", "Email", EMAIL),
        f("contact.phone", "Phone", PHONE),
      ],
    };
    modules.push(target);
    const { changes } = body;
    Object.assign(x, changes ?? {}, {
      target: id, lead_pipeline_id: null, deal_pipeline_id: null, deal_stage_id: null, routing: null,
      version: x.version + 1, updated_at: now(),
      fields: questions.map((q) => {
        const pick = body.fields.find((p) => p.question === q.key);
        const also = q.type === "email" ? { also: "contact.email" } : q.type === "phone" ? { also: "contact.phone" } : {};
        return { ...q, maps_to: pick ? { target_id: id, field_key: `module.${key(pick.label)}`, ...also } : null };
      }),
    });
    return json(201, { form: JSON.parse(answer(200, x).body) as Form, target });
  }

  /** `path` is the address after the origin, for example `/api/crm/forms?cursor=2`. */
  function handle(method: string, path: string, body?: unknown): StubReply {
    calls.push({ method, path, body });
    const url = new URL(path, "http://stub.local");
    const p = url.pathname.replace(/^\/api\/crm/, "");
    if (method === "GET" && p === "/pipelines") {
      if (url.searchParams.get("kind") === "lead") return json(200, options.leadPipelines === false ? [] : LEAD_PIPELINES);
      return json(200, PIPELINES);
    }
    if (method === "GET" && p === "/owners") return json(200, { owners: OWNERS });
    if (method === "GET" && p === "/forms/targets") return json(200, { items: [...TARGETS, ...modules] });
    if (method === "POST" && p === "/forms/preview") {
      const input = body as FormPreviewIn;
      const title = esc(input.design?.headline || input.name || "Untitled form");
      return { status: 200, contentType: "text/html; charset=utf-8", body: `<!doctype html><title>${title}</title><h1>${title}</h1>` };
    }
    if (options.mirror && method !== "GET") return refuse(409, "mirror_mode_create");
    if (method === "POST" && p === "/forms/pictures") {
      const name = (body as { name?: string } | null)?.name ?? null;
      return json(201, { id: "3f2b8c1e-5d4a-4b7e-9c11-0a1b2c3d4e5f", width: 1280, height: 853, bytes: 90000, name });
    }
    if (method === "GET" && p === "/forms/pictures") return json(200, { items: [] });
    if (p === "/forms") {
      if (method === "POST") {
        const input = body as FormIn;
        const bad = check(input, modules);
        if (bad) return bad;
        const made: Form = {
          ...copy(input),
          id: `form-new-${next++}`,
          status: "draft",
          version: 1,
          token: null,
          confirmation_mail: input.confirmation_mail ?? null,
          submissions_total: 0,
          created_by: OWNERS[0].email,
          created_at: now(),
          updated_at: now(),
        };
        forms.unshift(made);
        return answer(201, made);
      }
      const start = Number(url.searchParams.get("cursor") ?? 0);
      const status = url.searchParams.get("status");
      const rows = forms.filter((x) => !status || x.status === status);
      const end = start + pageSize;
      return json(200, { items: rows.slice(start, end).map(summary), next_cursor: end < rows.length ? String(end) : null });
    }
    // UX-1b2: run a failed answer again (`routes/crm/form_again.py`).
    const again = /^\/forms\/([^/]+)\/submissions\/([^/]+)\/retry$/.exec(p);
    if (again && method === "POST") {
      if (!admin) return refuse(403, "not_crm_admin");
      const row = options.submissions?.[decodeURIComponent(again[1])]?.find((x) => x.id === decodeURIComponent(again[2]));
      if (!row) return NOT_FOUND();
      if (row.outcome !== "failed") return refuse(409, "not_failed");
      if (!options.retryFails) Object.assign(row, { outcome: "created", record: { kind: "lead", id: "11111111-1111-1111-1111-111111111111" } });
      return json(200, { id: row.id, outcome: row.outcome, record: row.record });
    }
    const drafted = draftRoute(method, url, p, body);
    if (drafted) return drafted;
    const hit = /^\/forms\/([^/]+)(?:\/(publish|pause|close|rotate-token|embed|qr\.svg|submissions|test|module|confirmation-mail\/approve))?$/.exec(p);
    if (!hit) return NOT_FOUND();
    const form = forms.find((x) => x.id === decodeURIComponent(hit[1]));
    if (!form) return NOT_FOUND();
    const action = hit[2];
    const move = (status: FormStatus) => {
      Object.assign(form, { status, version: form.version + 1, updated_at: now() });
      form.token = status === "live" ? (form.token ?? tokenOf(form.id)) : null;
      return answer(200, form);
    };
    if (method === "POST" && action === "confirmation-mail/approve") {
      // S13b: a CRM admin who owns the mailbox. The body holds the version.
      if (!admin) return refuse(403, "not_crm_admin");
      if (options.mailOff) return refuse(409, "mail_off");
      if ((body as { version?: number } | undefined)?.version !== form.version) return refuse(409, "version_conflict", { version: form.version });
      const mailbox = form.confirmation_mail?.mailbox_account_id;
      if (!mailbox) return refuse(422, "mailbox_required");
      if (!myMailboxes.includes(mailbox)) return refuse(403, "not_mailbox_owner");
      approved.set(form.id, { by: OWNERS[0].email, at: now(), mail: mailKey(form.confirmation_mail) });
      Object.assign(form, { version: form.version + 1, updated_at: now() });
      return answer(200, form);
    }
    if (action === "submissions" && method === "GET") {
      const every = options.submissions?.[form.id] ?? [];
      const all = url.searchParams.get("failed") === "1" ? every.filter((x) => x.outcome === "failed") : every;
      const start = Number(url.searchParams.get("cursor") ?? 0);
      const end = start + pageSize;
      const tags = new Map<string | null, number>();
      for (const x of every) tags.set(x.tag, (tags.get(x.tag) ?? 0) + 1);
      const detail = url.searchParams.get("detail") === "1";
      return json(200, {
        items: all.slice(start, end).map((x) => (detail ? x : { ...x, answers: undefined, page_url: undefined })),
        next_cursor: end < all.length ? String(end) : null,
        ...(detail ? { counts: { total: every.length, by_tag: [...tags].map(([tag, count]) => ({ tag, count })) } } : {}),
        ...(detail && options.canRetry ? { can_retry: admin } : {}),
      });
    }
    if (action === "test" && method === "POST") return testOf(form, body as FormTestBody);
    if (method === "POST" && action) {
      if (!admin) return refuse(403, "not_crm_admin");
      if (form.status === "closed") return refuse(409, "form_closed");
      if (action === "rotate-token") {
        if (form.status === "draft") return refuse(409, "form_not_live");
        const token = `${tokenOf(form.id)}_${++rotations}`;
        form.seen_on = [];
        if (form.status === "live") form.token = token;
        return json(200, { token });
      }
      if (action === "module") return moduleOf(form, body as FormModuleIn);
      if (action === "publish") {
        // WF-6a: a publish names the version that its confirm showed. No body publishes the newest one.
        const shown = (body as { version?: number } | undefined)?.version;
        if (shown !== undefined && shown !== form.version) return refuse(409, "version_conflict", { version: form.version });
        if (form.status === "live") return answer(200, form);
        if (form.target === "deal") {
          // CRM-FORMS S7 (B2): a deal form needs its pipeline and an open stage.
          const pipeline = PIPELINES.find((p) => p.id === form.deal_pipeline_id);
          if (!pipeline) return refuse(422, "pipeline_not_found");
          const stage = pipeline.stages.find((s) => s.id === form.deal_stage_id);
          if (!stage) return refuse(422, "stage_not_in_pipeline");
          if (stage.type === "won" || stage.type === "lost") return refuse(422, "stage_closed");
        }
        return form.privacy_contact?.trim() ? move("live") : refuse(422, "privacy_contact_required");
      }
      if (form.status === "draft") return refuse(409, "form_not_live");
      if (action === "close") return move("closed");
      return form.status === "paused" ? answer(200, form) : move("paused");
    }
    if (method === "GET" && (action === "embed" || action === "qr.svg")) {
      if (form.status === "closed") return refuse(409, "form_closed");
      if (form.status === "draft") return refuse(409, "form_not_live");
      if (action === "embed") return json(200, embedOf(form));
      const tag = url.searchParams.get("tag");
      if (tag && !form.source_tags.includes(tag)) return refuse(422, "unknown_tag");
      return {
        status: 200,
        contentType: "image/svg+xml",
        body: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 5 5"><rect width="5" height="5" fill="white"/><path d="M1 1h1v1H1zM3 1h1v1H3zM2 2h1v1H2zM1 3h1v1H1zM3 3h1v1H3z"/></svg>',
      };
    }
    if (action) return NOT_FOUND();
    if (method === "GET") return answer(200, form);
    if (method === "PATCH") {
      const { version, ...input } = body as FormIn & { version: number };
      if (version !== form.version) return refuse(409, "version_conflict");
      const clash = Object.keys(waits.get(form.id)?.values ?? {}).filter((k) => k in input && !same((input as unknown as Keys)[k], contentOf(form)[k]));
      if (clash.length) return refuse(409, "draft_pending", { keys: clash });
      const moved =
        input.target !== form.target ||
        input.deal_pipeline_id !== form.deal_pipeline_id ||
        input.deal_stage_id !== form.deal_stage_id ||
        input.lead_pipeline_id !== form.lead_pipeline_id ||
        JSON.stringify(input.routing ?? null) !== JSON.stringify(form.routing ?? null);
      // WF-2a: a form that is not a draft takes a change from a CRM admin only, and a closed form moves no more.
      const answered = (options.submissions?.[form.id]?.length ?? 0) > 0;
      if (form.status !== "draft" && !admin) return refuse(403, "not_crm_admin");
      if (moved && form.status === "closed") return refuse(409, "form_closed");
      if (moved && answered && !admin) return refuse(409, "form_live");
      const bad = check(input, modules);
      if (bad) return bad;
      // A live or paused form takes the checks of a publish.
      if ((form.status === "live" || form.status === "paused") && !input.privacy_contact?.trim()) {
        return refuse(422, "privacy_contact_required");
      }
      if (input.confirmation_mail !== undefined && mailKey(input.confirmation_mail) !== mailKey(form.confirmation_mail)) {
        if (options.mailOff && input.confirmation_mail?.enabled) return refuse(409, "mail_off");
        const given = input.confirmation_mail;
        if (given?.enabled && !given.mailbox_account_id) return refuse(422, "mailbox_required");
        if (given?.mailbox_account_id && given.mailbox_account_id !== form.confirmation_mail?.mailbox_account_id
          && !myMailboxes.includes(given.mailbox_account_id)) return refuse(403, "not_mailbox_owner");
      }
      Object.assign(form, copy(input), { version: form.version + 1, updated_at: now() });
      return answer(200, form);
    }
    if (method === "DELETE") {
      if (form.status === "live" || form.status === "paused") return refuse(409, "form_live");
      forms.splice(forms.indexOf(form), 1);
      return { status: 204, contentType: "application/json", body: "" };
    }
    return NOT_FOUND();
  }

  /** A `fetch` that answers from the stub, so a test runs the real client. */
  const stubFetch = async (input: string, init?: RequestInit): Promise<Response> => {
    const body = typeof init?.body === "string" ? (JSON.parse(init.body) as unknown) : undefined;
    const reply = handle(init?.method ?? "GET", input, body);
    return new Response(reply.status === 204 ? null : reply.body, {
      status: reply.status,
      headers: { "Content-Type": reply.contentType },
    });
  };

  return { handle, fetch: stubFetch, calls, forms };
}
