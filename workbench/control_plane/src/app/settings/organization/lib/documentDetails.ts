/**
 * documentDetails: the company details that a quote prints, as a form
 * (OI-6a, task 7092).
 *
 * Owning spec: `project-docs/specs/organization_identity.md` §4a.
 *
 * This file holds the shapes, the words of each field and the store of the
 * form, with no React. `useDocumentDetails.ts` makes one store for the page,
 * and `CompanyDetailsTab.tsx` draws it.
 *
 * The rules of the store:
 *
 * 1. **The tab fails closed.** Only a 200 draws the form. A 401, a 403 or a
 *    404 draws no tab. A fault that the gateway names `details_unreadable`
 *    comes after its flag check and its right check, so the tab draws with the
 *    error and Try again. ⚠️ It never draws an empty form for a fault: an admin
 *    who saves that form wipes the details. Any other fault draws no tab,
 *    because the page cannot know that the org has the form.
 * 2. **The gateway checks each field.** There is no second check of a GSTIN, a
 *    PAN or an IFSC here. A 422 names each field, and the form puts each message
 *    beside its field. The one local check is that the validity is a number.
 * 3. **A save sends the time of the read as `If-Match`.** A 412 means that
 *    someone else saved. It keeps what the admin typed, names what changed, and
 *    the admin picks which one stays.
 * 4. **The store outlives the tab.** The page holds it, so a look at another tab
 *    keeps what the admin typed.
 *
 * Fence: `documentDetails.test.ts`.
 */

export interface Premises {
  name: string;
  address: string;
  state: string;
  gstin: string;
}

export interface DetailsDoc {
  company: Record<string, string>;
  premises: Premises[];
  payment: Record<string, string>;
  defaults: Record<string, string | number | null>;
}

/** The form holds each value as text. A premises has a key for React. */
export interface PremisesDraft extends Premises {
  key: string;
}
export interface Draft {
  company: Record<string, string>;
  premises: PremisesDraft[];
  payment: Record<string, string>;
  defaults: Record<string, string>;
}

export interface StateChoice {
  code: string;
  name: string;
  /** The first two digits of a GSTIN of this state. */
  gstin: string[];
}
export interface Choices {
  states: StateChoice[];
  currencies: string[];
  maxPremises: number;
}

export interface Saved {
  doc: DetailsDoc;
  updatedAt: string | null;
  updatedBy: string | null;
}

export type Group = "company" | "payment" | "defaults";

/** Each field: the words beside it, and how it is drawn. */
export interface FieldText {
  name: string;
  label: string;
  help?: string;
  /** More than one line. */
  lines?: boolean;
  /** The field takes the whole row. */
  wide?: boolean;
  type?: "email" | "tel" | "url";
  /** A code or a number: no spell check and no autofill. */
  code?: boolean;
}

export const FIELDS: Record<Group, FieldText[]> = {
  company: [
    { name: "legal_name", label: "Legal name", help: "As it is on your GST certificate." },
    { name: "trade_name", label: "Trade name", help: "The name that customers know, if it is different." },
    { name: "gstin", label: "GSTIN", help: "15 letters and digits, from your GST certificate.", code: true },
    { name: "pan", label: "PAN", help: "10 letters and digits, from your company's PAN card.", code: true },
    { name: "registered_address", label: "Registered address", lines: true, wide: true },
    { name: "phone", label: "Phone", type: "tel" },
    { name: "email", label: "Email", type: "email" },
    { name: "website", label: "Website", wide: true },
  ],
  payment: [
    { name: "bank_name", label: "Bank name" },
    { name: "account_number", label: "Account number", code: true },
    { name: "ifsc", label: "IFSC", help: "The 11-character code of your bank branch. It is on your cheque book.", code: true },
    { name: "upi", label: "UPI ID", help: "Such as yourcompany@bank.", code: true },
    {
      name: "payment_terms",
      label: "Payment terms",
      help: "Such as: 50% with the order, the balance before delivery.",
      lines: true,
      wide: true,
    },
  ],
  defaults: [
    { name: "validity_days", label: "Quote is valid for (days)", help: "How long a customer can accept your price." },
    { name: "currency", label: "Currency" },
    { name: "warranty", label: "Warranty", help: "Such as: 12 months from the date of delivery.", lines: true, wide: true },
    {
      name: "delivery_terms",
      label: "Delivery terms",
      help: "Such as: 4 weeks after the order. Transport is extra.",
      lines: true,
      wide: true,
    },
    { name: "signatory_name", label: "Name of the signatory", help: "The person who signs your quotes.", wide: true },
  ],
};

export const PREMISES_FIELDS: (keyof Premises)[] = ["name", "address", "state", "gstin"];

export type Phase = "checking" | "hidden" | "failed" | "ready";

export interface Conflict {
  current: Saved;
  /** The words of each field that the other save changed. */
  changed: string[];
}

export interface DetailsState {
  phase: Phase;
  choices: Choices;
  /** What the server holds, as this page last read it. */
  saved: Saved | null;
  draft: Draft;
  /** The message of each bad field, by path. A premises path has its key. */
  errors: Record<string, string>;
  /** Why the last save did not land, until the admin acts on it. */
  refusal: "invalid" | "conflict" | "fault" | null;
  /** It goes up at each 422, so the form moves the focus to the first bad field. */
  invalidCount: number;
  conflict: Conflict | null;
  saving: boolean;
}

export const LOAD_FAILED = "We cannot read the company details now. Nothing is lost. Try again in a few seconds.";
export const SAVE_FAILED = "Could not save the details. What you typed is still here, so try again.";
export const FIX_FIELDS = "Not saved. Correct the marked fields, then save again.";
export const CHANGED_BY_OTHER = "Not saved. Someone else changed these details.";
export const NOT_A_NUMBER = "Enter a whole number of days, such as 30.";

const NO_CHOICES: Choices = { states: [], currencies: [], maxPremises: 0 };

let nextKey = 0;
const newKey = () => `p${++nextKey}`;

const isRecord = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);

/** The answer of the gateway, or null when it does not have the shape. */
export function readSaved(body: unknown): Saved | null {
  if (!isRecord(body) || !isRecord(body.details)) return null;
  const { company, premises, payment, defaults } = body.details;
  if (!isRecord(company) || !isRecord(payment) || !isRecord(defaults) || !Array.isArray(premises)) return null;
  const has = (group: Group, values: Record<string, unknown>) =>
    FIELDS[group].every((f) => typeof values[f.name] === "string" || f.name === "validity_days");
  if (!has("company", company) || !has("payment", payment) || !has("defaults", defaults)) return null;
  const days = defaults.validity_days;
  if (days !== null && typeof days !== "number") return null;
  if (!premises.every((p) => isRecord(p) && PREMISES_FIELDS.every((k) => typeof p[k] === "string"))) return null;
  return {
    doc: body.details as unknown as DetailsDoc,
    updatedAt: typeof body.updated_at === "string" ? body.updated_at : null,
    updatedBy: typeof body.updated_by === "string" ? body.updated_by : null,
  };
}

export function readChoices(body: unknown): Choices | null {
  const raw = isRecord(body) ? body.choices : null;
  if (!isRecord(raw) || !Array.isArray(raw.states) || !Array.isArray(raw.currencies)) return null;
  return {
    states: raw.states as StateChoice[],
    currencies: raw.currencies as string[],
    maxPremises: typeof raw.max_premises === "number" ? raw.max_premises : 0,
  };
}

export function toDraft(doc: DetailsDoc): Draft {
  return {
    company: { ...doc.company },
    payment: { ...doc.payment },
    defaults: Object.fromEntries(Object.entries(doc.defaults).map(([k, v]) => [k, v === null ? "" : String(v)])),
    premises: doc.premises.map((p) => ({ ...p, key: newKey() })),
  };
}

/** The form with no keys, to compare two of them. */
const plain = (draft: Draft) =>
  JSON.stringify([
    ...(["company", "payment", "defaults"] as Group[]).map((g) => FIELDS[g].map((f) => draft[g][f.name] ?? "")),
    draft.premises.map((p) => PREMISES_FIELDS.map((k) => p[k])),
  ]);

export function isDirty(state: DetailsState): boolean {
  return state.saved !== null && plain(state.draft) !== plain(toDraft(state.saved.doc));
}

/** The body of a save, or null when the validity is not a whole number. */
export function toDoc(draft: Draft): DetailsDoc | null {
  const days = draft.defaults.validity_days.trim();
  if (days !== "" && !/^[0-9]{1,9}$/.test(days)) return null;
  return {
    company: draft.company,
    payment: draft.payment,
    defaults: { ...draft.defaults, validity_days: days === "" ? null : Number(days) },
    premises: draft.premises.map(({ name, address, state, gstin }) => ({ name, address, state, gstin })),
  };
}

/** The words of each field that differs between two saved documents. */
export function changedLabels(before: DetailsDoc, after: DetailsDoc): string[] {
  const out: string[] = [];
  for (const group of ["company", "payment", "defaults"] as Group[]) {
    for (const f of FIELDS[group]) if (before[group][f.name] !== after[group][f.name]) out.push(f.label);
  }
  for (let i = 0; i < Math.max(before.premises.length, after.premises.length); i++) {
    const [a, b] = [before.premises[i], after.premises[i]];
    if (!a || !b || PREMISES_FIELDS.some((k) => a[k] !== b[k])) out.push(`Premises ${i + 1}`);
  }
  return out;
}

/** The state of a GSTIN, by its first two digits, or "" for none. */
export function stateOfGstin(gstin: string, states: StateChoice[]): string {
  const digits = gstin.trim().slice(0, 2);
  return states.find((s) => s.gstin.includes(digits))?.code ?? "";
}

/** The code of a refusal. The gateway puts it in `detail.code`. */
function codeOf(body: unknown): string {
  const detail = isRecord(body) ? body.detail : null;
  return isRecord(detail) && typeof detail.code === "string" ? detail.code : "";
}

function messageOf(body: unknown): string {
  const detail = isRecord(body) ? body.detail : null;
  return isRecord(detail) && typeof detail.message === "string" ? detail.message : "";
}

/** The messages of a 422 by path. The row number of a premises becomes its key. */
function errorsOf(body: unknown, rows: PremisesDraft[]): Record<string, string> {
  const detail = isRecord(body) ? body.detail : null;
  const list = isRecord(detail) && Array.isArray(detail.errors) ? detail.errors : [];
  const out: Record<string, string> = {};
  for (const e of list) {
    if (!isRecord(e) || typeof e.field !== "string" || typeof e.message !== "string") continue;
    const path = e.field.replace(/^premises\.(\d+)\./, (whole, i) => {
      const row = rows[Number(i)];
      return row ? `premises.${row.key}.` : whole;
    });
    out[path] ??= e.message;
  }
  return out;
}

export const FIRST_STATE: DetailsState = {
  phase: "checking",
  choices: NO_CHOICES,
  saved: null,
  draft: { company: {}, payment: {}, defaults: { validity_days: "" }, premises: [] },
  errors: {},
  refusal: null,
  invalidCount: 0,
  conflict: null,
  saving: false,
};

export interface DetailsStore {
  get: () => DetailsState;
  subscribe: (listener: () => void) => () => void;
  /** Read the details. Try again calls it too. */
  load: () => Promise<void>;
  setField: (group: Group, name: string, value: string) => void;
  setPremises: (key: string, name: keyof Premises, value: string) => void;
  addPremises: () => string;
  removePremises: (key: string) => void;
  /** Put back what is saved. */
  discard: () => void;
  /** Save the form. It throws an `Error` with plain words when it did not land. */
  save: () => Promise<void>;
  /** After a 412: take the other save, and drop what the admin typed. */
  takeTheirs: () => void;
  /** After a 412: save what the admin typed over the other save. */
  keepMine: () => Promise<void>;
}

/** The form, apart from React, so a test drives it with an injected fetch. */
export function createDetailsStore(
  // Resolved at each call, so a fetch that a test stubs on the global still reaches it.
  fetch: typeof globalThis.fetch = (input, init) => globalThis.fetch(input, init),
): DetailsStore {
  let state = FIRST_STATE;
  const listeners = new Set<() => void>();
  const set = (patch: Partial<DetailsState>) => {
    state = { ...state, ...patch };
    for (const listener of listeners) listener();
  };

  /** An edit of the fields in *paths* clears their messages. */
  const edit = (draft: Draft, cleared: (path: string) => boolean) => {
    const errors = Object.fromEntries(Object.entries(state.errors).filter(([path]) => !cleared(path)));
    const mended = state.refusal === "invalid" && Object.keys(errors).length === 0;
    set({ draft, errors, refusal: mended ? null : state.refusal });
  };

  const load = async () => {
    let res: Response;
    try {
      res = await fetch("/api/settings/document-details", { cache: "no-store" });
    } catch {
      // No answer at all. The tab stays where it was: closed, or with its error.
      if (state.phase === "checking") set({ phase: "hidden" });
      return;
    }
    const body = await res.json().catch(() => null);
    const saved = res.status === 200 ? readSaved(body) : null;
    const choices = res.status === 200 ? readChoices(body) : null;
    if (saved && choices) {
      set({ ...FIRST_STATE, phase: "ready", choices, saved, draft: toDraft(saved.doc) });
    } else if (codeOf(body) === "details_unreadable" || res.status === 200) {
      set({ ...FIRST_STATE, phase: "failed" });
    } else if (state.phase !== "failed" || [401, 403, 404].includes(res.status)) {
      set({ ...FIRST_STATE, phase: "hidden" });
    }
  };

  const save = async () => {
    const { draft, saved } = state;
    if (saved === null || state.saving) return;
    const doc = toDoc(draft);
    if (doc === null) {
      set({
        errors: { ...state.errors, "defaults.validity_days": NOT_A_NUMBER },
        refusal: "invalid",
        invalidCount: state.invalidCount + 1,
      });
      throw new Error(FIX_FIELDS);
    }
    set({ saving: true, refusal: null, conflict: null });
    let res: Response;
    try {
      res = await fetch("/api/settings/document-details", {
        method: "PUT",
        headers: { "Content-Type": "application/json", ...(saved.updatedAt ? { "If-Match": saved.updatedAt } : {}) },
        body: JSON.stringify(doc),
      });
    } catch {
      set({ saving: false, refusal: "fault" });
      throw new Error(SAVE_FAILED);
    }
    const body = await res.json().catch(() => null);
    const stored = res.ok ? readSaved(body) : null;
    if (stored) {
      // An edit that came during the save stays, over the new saved details.
      const untouched = state.draft === draft;
      set({ saving: false, saved: stored, errors: {}, ...(untouched ? { draft: toDraft(stored.doc) } : {}) });
      return;
    }
    if (res.status === 422) {
      const errors = errorsOf(body, draft.premises);
      if (Object.keys(errors).length > 0) {
        set({ saving: false, errors, refusal: "invalid", invalidCount: state.invalidCount + 1 });
        throw new Error(FIX_FIELDS);
      }
    }
    if (res.status === 412) {
      const detail = isRecord(body) && isRecord(body.detail) ? body.detail : {};
      const current = readSaved(detail.current);
      if (current) {
        set({
          saving: false,
          refusal: "conflict",
          conflict: { current, changed: changedLabels(saved.doc, current.doc) },
        });
        throw new Error(CHANGED_BY_OTHER);
      }
    }
    set({ saving: false, refusal: "fault" });
    // The words of the gateway fit a refusal of this form. A fault gets ours.
    throw new Error((res.status === 413 || res.status === 422) && messageOf(body) ? messageOf(body) : SAVE_FAILED);
  };

  return {
    get: () => state,
    subscribe: (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    load,
    setField: (group, name, value) =>
      edit(
        { ...state.draft, [group]: { ...state.draft[group], [name]: value } },
        (path) => path === `${group}.${name}`,
      ),
    setPremises: (key, name, value) => {
      const premises = state.draft.premises.map((p) => {
        if (p.key !== key) return p;
        const next = { ...p, [name]: value };
        // The GSTIN fills the state, until the admin picks another state.
        const { states } = state.choices;
        if (name === "gstin" && (p.state === "" || p.state === stateOfGstin(p.gstin, states))) {
          next.state = stateOfGstin(value, states) || p.state;
        }
        return next;
      });
      // The state and the GSTIN agree or not together, so an edit of one clears both.
      const both = name === "gstin" || name === "state";
      edit({ ...state.draft, premises }, (path) =>
        both ? path === `premises.${key}.gstin` || path === `premises.${key}.state` : path === `premises.${key}.${name}`,
      );
    },
    addPremises: () => {
      const key = newKey();
      const row = { key, name: "", address: "", state: "", gstin: "" };
      edit({ ...state.draft, premises: [...state.draft.premises, row] }, () => false);
      return key;
    },
    removePremises: (key) =>
      edit(
        { ...state.draft, premises: state.draft.premises.filter((p) => p.key !== key) },
        (path) => path.startsWith(`premises.${key}.`) || path === "premises",
      ),
    discard: () => {
      if (state.saved) set({ draft: toDraft(state.saved.doc), errors: {}, refusal: null, conflict: null });
    },
    save,
    takeTheirs: () => {
      if (!state.conflict) return;
      const { current } = state.conflict;
      set({ saved: current, draft: toDraft(current.doc), errors: {}, refusal: null, conflict: null });
    },
    keepMine: () => {
      if (state.conflict) set({ saved: state.conflict.current, refusal: null, conflict: null });
      return save();
    },
  };
}
