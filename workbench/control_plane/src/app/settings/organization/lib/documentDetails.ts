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
 *    the admin picks which one stays. A 412 whose stored details are what this
 *    page sent is no conflict: the save landed, and only its answer was lost.
 * 4. **The store outlives the tab.** The page holds it, so a look at another tab
 *    keeps what the admin typed, and it keeps why a save did not land.
 * 5. **An act that drops text gives its way back** (`Step`). A step that comes
 *    late changes nothing when the form moved on, so it never writes over newer
 *    typing or puts old text on a newer save.
 * 6. **A save with no clear answer may have landed** (`unsure`). Until the page
 *    knows, the form counts as not saved, and a discard reads the details again.
 * 7. **The form stays in the organization of the read that filled it** (task 7249).
 *    A save names that organization, and the gateway refuses it when the session is
 *    in another one. The first read must be of the organization that the page shows. An
 *    answer of another organization never draws and never changes that name. After the
 *    page left its account, the store sends nothing. The typed text stays each time, and
 *    the store never tries again by itself.
 *
 * Fence: `documentDetails.test.ts`.
 */

import { accountHasLeft } from "@/lib/accountLeave";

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
  /** The layout, and each column that an admin turns on or off: "show" or "hide" (OI-6b-1). */
  format: Record<string, string>;
  /** The mode, "none" or "gst", and the GSTIN that sells (OI-6b-4). */
  tax: Record<string, string>;
  /** The number series of the quotes (OI-6b-3): the prefix and the first number, both text. */
  numbers: Record<string, string>;
}

/** The form holds each value as text. A premises has a key for React. */
export interface PremisesDraft extends Premises {
  key: string;
  /** The admin picked the state, so a new GSTIN does not move it. */
  picked: boolean;
}
export interface Draft {
  company: Record<string, string>;
  premises: PremisesDraft[];
  payment: Record<string, string>;
  defaults: Record<string, string>;
  format: Record<string, string>;
  tax: Record<string, string>;
  numbers: Record<string, string>;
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

export type Group = "company" | "payment" | "defaults" | "format" | "tax" | "numbers";

/** The layouts of a quote. ⚠️ The gateway owns the names (`LAYOUTS` of `document_details.py`). */
export const LAYOUTS = [
  { value: "standard", label: "Standard" },
  { value: "compact", label: "Compact - smaller text and rows, for long quotes" },
  { value: "spacious", label: "Spacious - larger text, a larger logo and more room" },
];

/** Each group but the premises. Each loop over the groups reads it, so none forgets one. */
const GROUPS: Group[] = ["company", "payment", "defaults", "format", "tax", "numbers"];

export const SHOW = "show";
export const HIDE = "hide";
export const NO_GST = "none";
export const CHARGE_GST = "gst";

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
  format: [
    {
      name: "layout",
      label: "Layout of a quote",
      help: "Each layout prints the same words. Only the sizes and the room change. A new download of an old quote also follows this choice.",
    },
    { name: "hsn_sac", label: "HSN/SAC column", help: "The tax code of each product." },
    { name: "unit", label: "Unit column", help: "Such as pieces, kilograms or hours." },
    {
      name: "discount",
      label: "Discount column",
      help: "A quote that gives a discount still prints it, so that the amounts add up.",
    },
    {
      name: "picture",
      label: "Picture column",
      help: "A small picture beside each product that has one. Add the pictures on the Products page of the CRM. A quote with very wide numbers leaves them out.",
    },
  ],
  tax: [
    {
      name: "mode",
      label: "GST on quotes",
      help: "Each quote then prints the GSTIN that sells. It prints the place of supply when each product has an HSN code of goods and the addresses settle the place. A quote in INR works out the GST when it has all that the tax needs. Else it says \"Tax as applicable\". A quote that has a GST sum keeps it. After GST goes off or the selling state changes, its next download asks for a save or for the next version.",
    },
    { name: "seller_gstin", label: "GSTIN that sells", help: "The address of this GSTIN prints at the top of a quote." },
  ],
  numbers: [
    { name: "prefix", label: "Start of the number", help: "Such as KM- for KM-0001. Leave it empty for 0001.", code: true },
    {
      name: "start",
      label: "First number",
      help: "To go on from your old quotes, type the next number of them. The numbers never go back, also with a new start of the number.",
      code: true,
    },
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
  /**
   * Why the last save did not land, until the admin acts on it. `blocked` is a
   * refusal that the same save would get again, so it offers no Try again.
   * `unread` is a discard that could not read what is saved. `account` means that the
   * browser is in another account now, so nothing of this form can go out.
   */
  refusal: "invalid" | "conflict" | "fault" | "blocked" | "unread" | "account" | null;
  /** The words of the refusal, or "". */
  refusalText: string;
  /** It goes up at each 422, so the form moves the focus to the first bad field. */
  invalidCount: number;
  conflict: Conflict | null;
  saving: boolean;
  /** A read is in flight: the first one, a Try again, or the one of a discard. */
  reading: boolean;
  /** A save got no clear answer, so `saved` may be older than what the gateway holds. */
  unsure: boolean;
}

export const LOAD_FAILED = "We cannot read the company details now. Nothing is lost. Try again in a few seconds.";
export const SAVE_FAILED = "Could not save the details. What you typed is still here, so try again.";
/** No clear answer came. It never says that the save did not land. */
export const SAVE_UNSURE =
  "The server did not answer, so the save may have landed. What you typed is still here. Try again to make sure.";
const NOT_SAVED = "Not saved.";
const NOT_DISCARDED = "Nothing was discarded.";
/** What to do about a refusal that a second try alone does not repair, by its status. */
const GATES: Record<number, { refusal: "fault" | "blocked"; words: string }> = {
  401: {
    refusal: "fault",
    words: "You are signed out. Sign in again in a new tab, then come back here. What you typed is still here.",
  },
  403: {
    refusal: "blocked",
    words: "Your account cannot change these details now. Ask another admin for the right. What you typed is still here.",
  },
  404: {
    refusal: "blocked",
    words: "This form is not open for your organization now. Copy what you typed before you leave this page.",
  },
};
export const SIGNED_OUT = `${NOT_SAVED} ${GATES[401].words}`;
export const NO_RIGHT = `${NOT_SAVED} ${GATES[403].words}`;
export const FORM_CLOSED = `${NOT_SAVED} ${GATES[404].words}`;
export const DISCARD_UNREAD =
  `${NOT_DISCARDED} Your last save may have landed, and we cannot read what is saved now. Try again in a few seconds.`;
const OTHER_ACCOUNT =
  "The account changed in this browser, so this page cannot save. What you typed is still here. Copy it, then load the page again.";
export const ACCOUNT_CHANGED = `${NOT_SAVED} ${OTHER_ACCOUNT}`;
export const DISCARD_ACCOUNT_CHANGED = `${NOT_DISCARDED} ${OTHER_ACCOUNT}`;
/** The organization of the form, for the gateway to compare (`routes/document_details.py`). */
export const EXPECTED_ORG = "X-Expected-Organization";
export const FIX_FIELDS = "Not saved. Correct the marked fields, then save again.";
export const CHANGED_BY_OTHER = "Not saved. Someone else changed these details.";
export const NOT_A_NUMBER = "Enter a whole number of days, such as 30.";

/** The message of the GSTIN that sells. An edit of a GSTIN or of an address can repair it, so each one clears it. */
const SELLER = "tax.seller_gstin";
const REPAIRS = new Set(["gstin", "address", "registered_address"]);

const NO_CHOICES: Choices = { states: [], currencies: [], maxPremises: 0 };

let nextKey = 0;
const newKey = () => `p${++nextKey}`;

const isRecord = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);

/** The answer of the gateway, or null when it does not have the shape. */
export function readSaved(body: unknown): Saved | null {
  if (!isRecord(body) || !isRecord(body.details)) return null;
  const { premises, defaults } = body.details;
  if (!isRecord(defaults) || !Array.isArray(premises)) return null;
  const details = body.details;
  const has = (group: Group) => {
    const values = details[group];
    return (
      isRecord(values) &&
      FIELDS[group].every((f) => typeof values[f.name] === "string" || f.name === "validity_days")
    );
  };
  if (!GROUPS.every(has)) return null;
  const days = defaults.validity_days;
  if (days !== null && typeof days !== "number") return null;
  if (!premises.every((p) => isRecord(p) && PREMISES_FIELDS.every((k) => typeof p[k] === "string"))) return null;
  return {
    doc: body.details as unknown as DetailsDoc,
    updatedAt: typeof body.updated_at === "string" ? body.updated_at : null,
    updatedBy: typeof body.updated_by === "string" ? body.updated_by : null,
  };
}

/** The organization that an answer belongs to, or null when it names none. */
export function readOrg(body: unknown): string | null {
  const id = isRecord(body) ? body.organization_id : null;
  return typeof id === "string" && id !== "" ? id : null;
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

/**
 * The form of a document. *rows* are the rows on the screen that the premises
 * came from. Each premises keeps the key of its row, so the focus stays in it.
 */
export function toDraft(doc: DetailsDoc, states: StateChoice[], rows: PremisesDraft[] = []): Draft {
  const same = rows.length === doc.premises.length;
  return {
    company: { ...doc.company },
    payment: { ...doc.payment },
    format: { ...doc.format },
    tax: { ...doc.tax },
    numbers: { ...doc.numbers },
    defaults: Object.fromEntries(Object.entries(doc.defaults).map(([k, v]) => [k, v === null ? "" : String(v)])),
    premises: doc.premises.map((p, i) => ({
      ...p,
      key: same ? rows[i].key : newKey(),
      // A state that the GSTIN does not name is one that an admin picked.
      picked: p.state !== "" && p.state !== stateOfGstin(p.gstin, states),
    })),
  };
}

/** With no GST, nobody sells with it. So a pick that stays in the form is no change. */
const taxOf = (tax: Record<string, string>) => (tax.mode === CHARGE_GST ? tax : { ...tax, seller_gstin: "" });

/** The values alone, to compare two forms or two documents. */
const plain = (from: Draft | DetailsDoc) =>
  JSON.stringify([
    ...GROUPS.map((g) => FIELDS[g].map((f) => String((g === "tax" ? taxOf(from.tax) : from[g])[f.name] ?? ""))),
    from.premises.map((p) => PREMISES_FIELDS.map((k) => p[k])),
  ]);

/** The form holds something that is not known to be saved. */
export function isDirty(state: DetailsState): boolean {
  return state.saved !== null && (state.unsure || plain(state.draft) !== plain(state.saved.doc));
}

// The words of a text as the gateway keeps it (`_clean` of `document_details.py`).
const CODES = new Set(["gstin", "pan", "ifsc", "seller_gstin"]);
const HIDDEN = /[\u200B\u200E\u200F\u2060\uFEFF\u202A-\u202E\u2066-\u2069]|\p{Cs}/gu;
const LINE_BREAK = /\r\n|[\n\r\v\f\u001C-\u001E\u0085\u2028\u2029]/;

const oneLine = (raw: string) => raw.replace(HIDDEN, "").replace(/\p{Cc}/gu, " ").split(/\s+/).filter(Boolean).join(" ");

function cleanText(name: string, raw: string, lines = false): string {
  if (lines) return raw.split(LINE_BREAK).map(oneLine).join("\n").replace(/^\n+|\n+$/g, "");
  const value = oneLine(raw);
  if (name === "start" && /^[0-9]+$/.test(value)) return value.replace(/^0+(?=[0-9])/, "");
  return CODES.has(name) ? value.replace(/[ -]/g, "").toUpperCase() : value;
}

const cleanPremises = (p: Premises): Premises => ({
  name: cleanText("name", p.name),
  address: cleanText("address", p.address, true),
  state: cleanText("state", p.state),
  gstin: cleanText("gstin", p.gstin),
});
const hasText = (p: Premises) => PREMISES_FIELDS.some((k) => p[k] !== "");

/**
 * The document as the gateway stores it. It is only to tell the save of this
 * page from the save of someone else. It checks no field, since the gateway checks
 * each one before it answers 412. ⚠️ The rule is
 * `clean_doc` of `gateway/document_details.py`. Both read the cases of
 * `tests/fixtures/document_details_clean_cases.json`, so a change of one alone fails.
 */
export function cleanDoc(doc: DetailsDoc): DetailsDoc {
  const group = (g: Group) =>
    Object.fromEntries(
      FIELDS[g].map((f) => {
        const raw = doc[g][f.name];
        return [f.name, typeof raw === "string" ? cleanText(f.name, raw, f.lines) : raw];
      }),
    );
  const defaults = group("defaults");
  const format = group("format") as Record<string, string>;
  const tax = group("tax") as Record<string, string>;
  const numbers = group("numbers") as Record<string, string>;
  const mode = tax.mode || NO_GST;
  return {
    company: group("company") as Record<string, string>,
    payment: group("payment") as Record<string, string>,
    defaults: { ...defaults, currency: defaults.currency || "INR" },
    format: Object.fromEntries(Object.entries(format).map(([k, v]) => [k, v || (k === "layout" ? LAYOUTS[0].value : k === "picture" ? HIDE : SHOW)])),
    // With no GST, nobody sells with it, so no old pick stays.
    tax: { mode, seller_gstin: mode === NO_GST ? "" : tax.seller_gstin },
    numbers: { prefix: numbers.prefix, start: numbers.start || "1" },
    premises: doc.premises.map(cleanPremises).filter(hasText),
  };
}

/** The body of a save, or null when the validity is not a whole number. */
export function toDoc(draft: Draft): DetailsDoc | null {
  const days = draft.defaults.validity_days.trim();
  if (days !== "" && !/^[0-9]{1,9}$/.test(days)) return null;
  return {
    company: draft.company,
    payment: draft.payment,
    format: draft.format,
    tax: draft.tax,
    numbers: draft.numbers,
    defaults: { ...draft.defaults, validity_days: days === "" ? null : Number(days) },
    premises: draft.premises.map(({ name, address, state, gstin }) => ({ name, address, state, gstin })),
  };
}

/** The words of each field that differs between two saved documents. */
export function changedLabels(before: DetailsDoc, after: DetailsDoc): string[] {
  const out: string[] = [];
  for (const group of GROUPS) {
    for (const f of FIELDS[group]) if (before[group][f.name] !== after[group][f.name]) out.push(f.label);
  }
  for (let i = 0; i < Math.max(before.premises.length, after.premises.length); i++) {
    const [a, b] = [before.premises[i], after.premises[i]];
    if (!a || !b || PREMISES_FIELDS.some((k) => a[k] !== b[k])) out.push(`Premises ${i + 1}`);
  }
  return out;
}

export interface Seller {
  gstin: string;
  /** The place that prints with this GSTIN. */
  place: string;
}

/**
 * Who can sell: each GSTIN of the form once, with the place that prints for it. Two
 * places can share a GSTIN. Then it is the first one with an address, as in `_selling`
 * of `quote_document.py`.
 */
export function sellersOf(draft: Draft): Seller[] {
  const all = [
    { gstin: draft.company.gstin ?? "", place: "Registered address", address: draft.company.registered_address ?? "" },
    ...draft.premises.map((p, i) => ({ ...p, place: p.name.trim() || `Premises ${i + 1}` })),
  ].map((s) => ({ gstin: cleanText("gstin", s.gstin), place: s.place, prints: cleanText("address", s.address, true) !== "" }));
  return [...new Set(all.map((s) => s.gstin))].filter(Boolean).map((gstin) => {
    const same = all.filter((s) => s.gstin === gstin);
    return { gstin, place: (same.find((s) => s.prints) ?? same[0]).place };
  });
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
  draft: { company: {}, payment: {}, defaults: { validity_days: "" }, format: {}, tax: {}, numbers: {}, premises: [] },
  errors: {},
  refusal: null,
  refusalText: "",
  invalidCount: 0,
  conflict: null,
  saving: false,
  reading: false,
  unsure: false,
};

/**
 * The way back from an act that dropped text, and the way to do it again. Each
 * answers false when the form moved on after the act, and then it changed
 * nothing. A second call of the same one is safe.
 */
export interface Step {
  undo: () => boolean;
  redo: () => boolean;
}

/** What a discard did. */
export interface Discarded {
  step: Step;
  /** It read the details again, so the form can show a save that landed with no answer. */
  reread: boolean;
}

export interface DetailsStore {
  get: () => DetailsState;
  subscribe: (listener: () => void) => () => void;
  /** Read the details. Try again calls it too. A call while a read runs does nothing. */
  load: () => Promise<void>;
  setField: (group: Group, name: string, value: string) => void;
  setPremises: (key: string, name: keyof Premises, value: string) => void;
  addPremises: () => string;
  removePremises: (key: string) => Step;
  /**
   * Put back what is saved. After a save with no clear answer, it reads the
   * details again first, so it never shows an old value as saved. It throws an
   * `Error` with plain words when that read fails, and then it drops nothing. It
   * gives null, and drops nothing, when the admin typed during the read.
   */
  discard: () => Promise<Discarded | null>;
  /** Save the form. It throws an `Error` with plain words when it did not land. */
  save: () => Promise<void>;
  /** After a 412: take the other save, and drop what the admin typed. */
  takeTheirs: () => Step;
  /** After a 412: save what the admin typed over the other save. */
  keepMine: () => Promise<void>;
}

/** The form, apart from React, so a test drives it with an injected fetch. */
export function createDetailsStore(
  /** The organization that the page shows, or null while the page does not know it. */
  page: () => string | null,
  // Resolved at each call, so a fetch that a test stubs on the global still reaches it.
  fetch: typeof globalThis.fetch = (input, init) => globalThis.fetch(input, init),
  left: () => boolean = accountHasLeft,
): DetailsStore {
  let state = FIRST_STATE;
  /** The organization of the read that filled the form. Nothing changes it after that. */
  let org: string | null = null;
  /**
   * The form that is on the screen, by number. A load, a discard and "their
   * version" each put a new one there. A row goes back only into its own form.
   */
  let form = 0;
  let lastForm = 0;
  const newForm = () => (form = ++lastForm);
  /** What went out with no clear answer. The gateway may hold any of these. */
  let unanswered: DetailsDoc[] = [];
  const listeners = new Set<() => void>();
  const set = (patch: Partial<DetailsState>) => {
    state = { ...state, ...patch };
    for (const listener of listeners) listener();
  };

  /** An edit of the fields in *paths* clears their messages. */
  const edit = (draft: Draft, cleared: (path: string) => boolean) => {
    const errors = Object.fromEntries(Object.entries(state.errors).filter(([path]) => !cleared(path)));
    const mended = state.refusal === "invalid" && Object.keys(errors).length === 0;
    set({ draft, errors, ...(mended ? { refusal: null, refusalText: "" } : {}) });
  };

  /**
   * Put another form on the screen, and give the way back to this one. *back*
   * is what the way back does not restore as it was.
   */
  const replace = (patch: Partial<DetailsState>, back: Partial<DetailsState> = {}): Step => {
    const shot = () => {
      const { saved, draft, errors, refusal, refusalText, conflict } = state;
      return { form, at: { saved, draft, errors, refusal, refusalText, conflict } };
    };
    const before = shot();
    before.at = { ...before.at, ...back };
    newForm();
    set(patch);
    const after = shot();
    const go = (from: typeof before, to: typeof before) => () => {
      if (form === to.form) return true;
      const moved =
        form !== from.form ||
        state.saving ||
        state.reading ||
        state.saved !== from.at.saved ||
        state.conflict !== from.at.conflict ||
        plain(state.draft) !== plain(from.at.draft);
      if (moved) return false;
      form = to.form;
      set(to.at);
      return true;
    };
    return { undo: go(after, before), redo: go(before, after) };
  };

  /**
   * One read, or null when no answer came. One runs at a time: see `reading`.
   * "other" means that the answer is not for the account of this form.
   */
  const read = async () => {
    if (left()) return "other" as const;
    set({ reading: true });
    try {
      const res = await fetch("/api/settings/document-details", { cache: "no-store" });
      const body = await res.json().catch(() => null);
      const from = res.status === 200 ? readOrg(body) : null;
      // The account can change while the read runs.
      if (left() || (from !== null && from !== (org ?? page()))) return "other" as const;
      // An answer that names no organization cannot fill a form that must name one.
      const saved = from !== null ? readSaved(body) : null;
      return { status: res.status, body, from, saved, choices: res.status === 200 ? readChoices(body) : null };
    } catch {
      return null;
    } finally {
      set({ reading: false });
    }
  };

  const load = async () => {
    // A second answer would put a new form over what the admin typed after the first.
    if (state.reading) return;
    const got = await read();
    if (got === null) {
      // No answer at all. The tab stays where it was: closed, or with its error.
      if (state.phase === "checking") set({ phase: "hidden" });
      return;
    }
    if (got === "other") {
      if (state.saved === null) set({ ...FIRST_STATE, phase: "hidden" });
      else refuse("account", ACCOUNT_CHANGED);
      return;
    }
    const { status, body, from, saved, choices } = got;
    if (saved && choices) {
      org = from;
      newForm();
      unanswered = [];
      set({ ...FIRST_STATE, phase: "ready", choices, saved, draft: toDraft(saved.doc, choices.states) });
    } else if (codeOf(body) === "details_unreadable" || status === 200) {
      set({ ...FIRST_STATE, phase: "failed" });
    } else if (state.phase !== "failed" || status in GATES) {
      set({ ...FIRST_STATE, phase: "hidden" });
    }
  };

  /** The save did not land. The words stay in the state, so a look at another tab keeps them. */
  const refuse = (refusal: DetailsState["refusal"], words: string, patch: Partial<DetailsState> = {}) => {
    set({ saving: false, refusal, refusalText: words, ...patch });
    return new Error(words);
  };

  /** *current* is a save of this page, whose answer was lost. */
  const isOurs = (current: Saved) => {
    const holds = plain(current.doc);
    return unanswered.some((sent) => holds === plain(cleanDoc(sent)));
  };
  /** The refusal that asks the admin which version stays. */
  const question = (current: Saved, base: Saved) => ({
    refusal: "conflict" as const,
    refusalText: CHANGED_BY_OTHER,
    conflict: { current, changed: changedLabels(base.doc, current.doc) },
  });

  const discard = async (): Promise<Discarded | null> => {
    const { draft, saved } = state;
    if (saved === null || state.saving || state.reading) return null;
    const clean = { errors: {}, refusal: null, refusalText: "", conflict: null, unsure: false };
    const { states } = state.choices;
    if (!state.unsure) {
      return { step: replace({ ...clean, draft: toDraft(saved.doc, states) }), reread: false };
    }
    const got = await read();
    if (got === "other") throw refuse("account", DISCARD_ACCOUNT_CHANGED);
    const current = got?.saved;
    if (!current) {
      const gate = got && GATES[got.status];
      throw refuse(gate?.refusal === "blocked" ? "blocked" : "unread", gate ? `${NOT_DISCARDED} ${gate.words}` : DISCARD_UNREAD);
    }
    // The typed text goes on top of what is saved now. When someone else saved it,
    // the admin picks which one stays, as after a 412.
    const mine = plain(current.doc) === plain(saved.doc) || isOurs(current);
    const typed = mine ? { ...clean, saved: current } : { ...clean, saved, ...question(current, saved) };
    if (current.updatedAt !== saved.updatedAt) unanswered = [];
    if (state.draft !== draft) {
      set(typed);
      return null;
    }
    return { step: replace({ ...clean, saved: current, draft: toDraft(current.doc, states) }, typed), reread: true };
  };

  const save = async () => {
    const { draft, saved } = state;
    if (saved === null || state.saving || state.reading) return;
    const doc = toDoc(draft);
    if (doc === null) {
      throw refuse("invalid", FIX_FIELDS, {
        errors: { ...state.errors, "defaults.validity_days": NOT_A_NUMBER },
        invalidCount: state.invalidCount + 1,
      });
    }
    set({ saving: true, refusal: null, refusalText: "", conflict: null });

    const landed = (stored: Saved) => {
      unanswered = [];
      // An edit that came during the save stays, over the new saved details.
      const untouched = state.draft === draft;
      // The gateway drops a premises with no text, so its row has no key to keep.
      const rows = draft.premises.filter((p) => hasText(cleanPremises(p)));
      const next = untouched ? { draft: toDraft(stored.doc, state.choices.states, rows) } : {};
      set({ saving: false, saved: stored, errors: {}, unsure: false, ...next });
    };
    /** No clear answer, so the write may have landed. */
    const lost = (words = SAVE_UNSURE) => {
      unanswered.push(doc);
      return refuse("fault", words, { unsure: true });
    };

    let base = saved;
    for (;;) {
      // In the loop, because the account can change between two sends of one save.
      if (left()) throw refuse("account", ACCOUNT_CHANGED);
      let res: Response;
      try {
        res = await fetch("/api/settings/document-details", {
          method: "PUT",
          headers: {
            "Content-Type": "application/json",
            ...(org ? { [EXPECTED_ORG]: org } : {}),
            ...(base.updatedAt ? { "If-Match": base.updatedAt } : {}),
          },
          body: JSON.stringify(doc),
        });
      } catch {
        throw lost();
      }
      const body = await res.json().catch(() => null);
      const stored = res.ok ? readSaved(body) : null;
      if (stored) return landed(stored);
      if (res.status === 412) {
        const detail = isRecord(body) && isRecord(body.detail) ? body.detail : {};
        const current = readSaved(detail.current);
        if (!current) throw lost();
        if (plain(current.doc) === plain(cleanDoc(doc))) return landed(current);
        if (isOurs(current)) {
          // An earlier save of this page landed with no answer, and the admin typed
          // more after it. Nobody else saved, so this save goes on top of that one.
          unanswered = [];
          base = current;
          set({ saved: current, unsure: false });
          continue;
        }
        unanswered = [];
        throw refuse("conflict", CHANGED_BY_OTHER, { ...question(current, base), unsure: false });
      }
      if (res.status === 409 && codeOf(body) === "other_organization") throw refuse("account", ACCOUNT_CHANGED);
      if (res.status === 422) {
        const errors = errorsOf(body, draft.premises);
        if (Object.keys(errors).length > 0) {
          throw refuse("invalid", FIX_FIELDS, { errors, invalidCount: state.invalidCount + 1 });
        }
      }
      const gate = GATES[res.status];
      if (gate) throw refuse(gate.refusal, `${NOT_SAVED} ${gate.words}`);
      // The words of the gateway fit a refusal of this form. A fault gets ours.
      if ((res.status === 413 || res.status === 422) && messageOf(body)) throw refuse("blocked", messageOf(body));
      // The gateway names a write that failed. Its words are plain, but it can fail after
      // the write went out, so the form still counts as not known.
      throw lost(codeOf(body) === "details_not_saved" ? SAVE_FAILED : SAVE_UNSURE);
    }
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
        (path) => path === `${group}.${name}` || (path === SELLER && (group === "tax" || REPAIRS.has(name))),
      ),
    setPremises: (key, name, value) => {
      const premises = state.draft.premises.map((p) => {
        if (p.key !== key) return p;
        const next = { ...p, [name]: value };
        // The GSTIN fills the state, until the admin picks one. A GSTIN that is half
        // typed names no state, so the state waits for the first two digits.
        if (name === "state") next.picked = value !== "";
        if (name === "gstin" && !p.picked) next.state = stateOfGstin(value, state.choices.states) || p.state;
        return next;
      });
      // The state and the GSTIN agree or not together, so an edit of one clears both.
      const both = name === "gstin" || name === "state";
      edit({ ...state.draft, premises }, (path) => {
        if (path === SELLER) return REPAIRS.has(name);
        return both
          ? path === `premises.${key}.gstin` || path === `premises.${key}.state`
          : path === `premises.${key}.${name}`;
      });
    },
    addPremises: () => {
      const key = newKey();
      const row = { key, name: "", address: "", state: "", gstin: "", picked: false };
      edit({ ...state.draft, premises: [...state.draft.premises, row] }, () => false);
      return key;
    },
    removePremises: (key) => {
      const own = form;
      const rows = state.draft.premises;
      const at = rows.findIndex((p) => p.key === key);
      const below = new Set(rows.slice(at + 1).map((p) => p.key));
      const has = () => state.draft.premises.some((p) => p.key === key);
      const drop = () =>
        edit(
          { ...state.draft, premises: state.draft.premises.filter((p) => p.key !== key) },
          (path) => path.startsWith(`premises.${key}.`) || path === "premises",
        );
      const step = (act: () => boolean) => () => form === own && act();
      drop();
      return {
        // Only this row comes back, over the row that was under it. The rest stays as it is now.
        undo: step(() => {
          if (at < 0 || has()) return true;
          const now = state.draft.premises;
          const under = now.findIndex((p) => below.has(p.key));
          const to = under < 0 ? now.length : under;
          edit({ ...state.draft, premises: [...now.slice(0, to), rows[at], ...now.slice(to)] }, (path) => path === SELLER);
          return true;
        }),
        // A row that the admin changed after Undo stays: the next Undo could not give that text back.
        redo: step(() => {
          const now = state.draft.premises.find((p) => p.key === key);
          if (now && PREMISES_FIELDS.some((k) => now[k] !== rows[at][k])) return false;
          drop();
          return true;
        }),
      };
    },
    discard,
    save,
    takeTheirs: () => {
      const current = state.conflict?.current;
      if (!current) return replace({});
      const draft = toDraft(current.doc, state.choices.states);
      return replace({ saved: current, draft, errors: {}, refusal: null, refusalText: "", conflict: null });
    },
    keepMine: () => {
      if (state.conflict) set({ saved: state.conflict.current, refusal: null, refusalText: "", conflict: null });
      return save();
    },
  };
}
