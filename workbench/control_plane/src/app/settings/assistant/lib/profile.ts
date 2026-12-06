/**
 * The Assistant pane's logic (WS-63 PZ-7, `personalization.md` §4.3, §7).
 *
 * Types, caps, the fetch helpers and the merge rules. No React here, so every
 * rule has a pure test. The routes are the proxies under
 * `/api/auth/me/assistant-profile`.
 *
 * ⚠️ `address` and `style` are written WHOLE: the gateway replaces the
 * sub-object. So a save builds the value from the current server state plus
 * the one edit, drops a cleared key (never "" or null), and takes the
 * answer, the full profile, as the new state.
 */

import { invalidate, put } from "@/lib/dataCache";
import { filenameFromDisposition } from "@/lib/export";

export const FACT_KINDS = ["about", "routine", "preference", "work", "relationship"] as const;
export type FactKind = (typeof FACT_KINDS)[number];
export const FORMALITIES = ["casual", "neutral", "formal"] as const;
export type Formality = (typeof FORMALITIES)[number];
export const GREETINGS = ["none", "brief", "warm"] as const;
export type Greeting = (typeof GREETINGS)[number];
export const LENGTHS = ["short", "default", "detailed"] as const;
export type Length = (typeof LENGTHS)[number];

/** The gateway's caps (`assistant_profile.py`). */
export const CAPS = {
  name: 40,
  language: 16,
  /** Most tags in `style.languages` (PZ-52). */
  languages: 6,
  notes: 5,
  note: 200,
  fact: 300,
  facts: 40,
  alias: 60,
  aliases: 50,
  email: 254,
} as const;

export interface Address {
  name?: string;
  formality?: Formality;
  greeting?: Greeting;
}
export interface Style {
  length?: Length;
  /** Always the first tag of `languages` (PZ-52, R6 dual write). */
  language?: string;
  /** The languages the member speaks, most preferred first (PZ-52). */
  languages?: string[];
  /** The member ordered this answer language (personalization.md 5.3). */
  language_fixed?: boolean;
  notes?: string[];
}
// ── The interview (PZ-26, PZ-27, `personalization.md` §14.3 and §14.4) ────

/**
 * The areas of the interview, in the order it asks. `AREAS` in
 * `packages/acb_common/acb_common/assistant_profile.py` is the one table.
 * Fence: `interviewAreas.test.ts` reads that file and compares.
 */
export const INTERVIEW_AREAS = [
  { id: "name", label: "What to call you", question: "What should I call you, and how formal should I be?" },
  { id: "language", label: "Your language", question: "Which language should I answer you in?" },
  { id: "role", label: "Your role", question: "What is your role, and what takes most of your week?" },
  { id: "goals", label: "Your goals", question: "What are the one to three things you most want to move this quarter?" },
  { id: "good_day", label: "A good day", question: "What makes a day a win for you?" },
  { id: "decisions", label: "How you decide", question: "Do you want options with a recommendation, or only the answer?" },
  { id: "detail", label: "How much detail", question: "Do you want the headline first, or the full reasoning?" },
  { id: "rhythm", label: "Your rhythm", question: "When do you do deep work, and when must I not interrupt?" },
  { id: "channels", label: "Where to reach you", question: "What must reach you on WhatsApp, and what can wait for the web?" },
  { id: "energy", label: "What you enjoy", question: "Which part of your work do you enjoy most?" },
  { id: "peeves", label: "What annoys you", question: "Is there something that assistants do that annoys you?" },
  { id: "people", label: "People you work with", question: "Who do you work with most?" },
] as const;
export type InterviewAreaId = (typeof INTERVIEW_AREAS)[number]["id"];

/** The state of an area. An area with no entry is open. */
export const INTERVIEW_STATES = ["asked", "answered", "skipped", "never"] as const;
export type InterviewState = (typeof INTERVIEW_STATES)[number];

export interface Interview {
  started_at?: string;
  last_asked_at?: string;
  sitting_at?: string;
  areas: Partial<Record<InterviewAreaId, { state: InterviewState; at?: string }>>;
}

/** The label of an area id, or "" for an id this build does not know. */
export function areaLabel(id: string | undefined): string {
  return INTERVIEW_AREAS.find((a) => a.id === id)?.label ?? "";
}

const AREA_IDS: readonly string[] = INTERVIEW_AREAS.map((a) => a.id);
const STATE_IDS: readonly string[] = INTERVIEW_STATES;

/** Keep the known areas and states. An unknown one drops alone. */
function normalizeInterview(raw: unknown): Interview | undefined {
  if (!raw || typeof raw !== "object") return undefined;
  const r = raw as Record<string, unknown>;
  const out: Interview = { areas: {} };
  for (const key of ["started_at", "last_asked_at", "sitting_at"] as const) {
    if (typeof r[key] === "string") out[key] = r[key];
  }
  const stored = r.areas && typeof r.areas === "object" ? (r.areas as Record<string, unknown>) : {};
  for (const [id, entry] of Object.entries(stored)) {
    if (!AREA_IDS.includes(id) || !entry || typeof entry !== "object") continue;
    const e = entry as { state?: unknown; at?: unknown };
    if (typeof e.state !== "string" || !STATE_IDS.includes(e.state)) continue;
    out.areas[id as InterviewAreaId] = {
      state: e.state as InterviewState,
      ...(typeof e.at === "string" ? { at: e.at } : {}),
    };
  }
  return out;
}

// ── Celebrations (PZ-43, `personalization.md` §16.6) ──────────────────────

/**
 * The birthday is a month and a day. The profile keeps NO year, so the type
 * has no year and the form has no year field. `festivals` holds ids of the
 * list that the server offers, and `work_anniversary` is off by default.
 */
export interface Celebrations {
  birthday?: { month: number; day: number };
  festivals: string[];
  work_anniversary: boolean;
}
export interface Festival {
  id: string;
  name: string;
}
/** What the profile read says about celebrations: the flag of the organization, and the list. */
export interface CelebrationsGate {
  enabled: boolean;
  festivals: Festival[];
}

export const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
] as const;

/** The most days of a month. February has 29, so a 29 February birthday can be set. */
const MONTH_DAYS = [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31] as const;
export function daysInMonth(month: number): number {
  return MONTH_DAYS[month - 1] ?? 31;
}

/** True when the organization has the concerns on (`concerns_enabled`, PZ-55). */
export function concernsGate(raw: unknown): boolean {
  return !!raw && typeof raw === "object" && (raw as { concerns_enabled?: unknown }).concerns_enabled === true;
}

export function celebrationsGate(raw: unknown): CelebrationsGate {
  const r = (raw && typeof raw === "object" ? raw : {}) as {
    celebrations_enabled?: unknown;
    festival_catalogue?: unknown;
  };
  const list = Array.isArray(r.festival_catalogue) ? r.festival_catalogue : [];
  const festivals = list.filter(
    (f): f is Festival =>
      !!f && typeof f === "object" && typeof (f as Festival).id === "string" && typeof (f as Festival).name === "string",
  );
  return { enabled: r.celebrations_enabled === true, festivals };
}

/** A stored value, read leniently. A part of the wrong shape drops. */
export function normalizeCelebrations(raw: unknown): Celebrations | undefined {
  if (!raw || typeof raw !== "object") return undefined;
  const r = raw as Record<string, unknown>;
  const b = r.birthday as { month?: unknown; day?: unknown } | undefined;
  const out: Celebrations = {
    festivals: Array.isArray(r.festivals) ? r.festivals.filter((x): x is string => typeof x === "string") : [],
    work_anniversary: r.work_anniversary === true,
  };
  if (b && Number.isInteger(b.month) && Number.isInteger(b.day)) {
    out.birthday = { month: b.month as number, day: b.day as number };
  }
  return out;
}

/** The new `celebrations` value: the current one plus one edit. A null birthday clears it. */
export function mergeCelebrations(
  current: Celebrations | undefined,
  edit: { birthday?: { month: number; day: number } | null; festivals?: string[]; work_anniversary?: boolean },
): Celebrations {
  const base: Celebrations = current ?? { festivals: [], work_anniversary: false };
  const { birthday: _old, ...rest } = base;
  const birthday = "birthday" in edit ? edit.birthday : base.birthday;
  return {
    ...rest,
    ...(edit.festivals ? { festivals: edit.festivals } : {}),
    ...(edit.work_anniversary !== undefined ? { work_anniversary: edit.work_anniversary } : {}),
    ...(birthday ? { birthday: { month: birthday.month, day: birthday.day } } : {}),
  };
}

export interface Fact {
  id: string;
  text: string;
  kind: FactKind;
  source?: string;
  at?: string;
  /** The interview area that this fact answers (PZ-26, §14.3). */
  area?: InterviewAreaId;
}
/**
 * A topic the member asked the assistant to watch (PZ-54, PZ-55,
 * `personalization.md` §20.1). The gateway stores it as a fact with the kind
 * `concern`. Only the offer card of the chat adds one. In Settings the member
 * edits its text or deletes it, under "What I watch". It never shows in the
 * list of facts.
 */
export const CONCERN = "concern";
export interface Concern {
  id: string;
  text: string;
  kind: typeof CONCERN;
  source?: string;
  at?: string;
}
export interface Alias {
  id: string;
  alias: string;
  email: string;
}
export interface Profile {
  v: number;
  learning: boolean;
  /** The interview state (PZ-26). Absent until the member starts or declines. */
  interview?: Interview;
  /** The birthday, the festival picks and the work anniversary (PZ-43). Absent until the member sets one. */
  celebrations?: Celebrations;
  address: Address;
  style: Style;
  aliases: Alias[];
  /** The plain facts. A concern is never one of them. */
  facts: Fact[];
  /** The topics the member watches (PZ-55). They count in the cap of the facts. */
  concerns: Concern[];
}

export const EMPTY_PROFILE: Profile = {
  v: 1,
  learning: true,
  address: {},
  style: {},
  aliases: [],
  facts: [],
  concerns: [],
};

export const KIND_LABELS: Record<FactKind, string> = {
  about: "About me",
  routine: "Routine",
  preference: "Preference",
  work: "Work",
  relationship: "Relationship",
};

/** A failed call. `status` 0 means the request never reached the proxy. */
export class ProfileError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

/** The text of a gateway error body. It is a string, or an array of pydantic errors. */
export function errorText(detail: unknown, status = 0): string {
  if (typeof detail === "string" && detail.trim()) return friendly(detail, status);
  if (Array.isArray(detail)) {
    const msgs = detail
      .map((d) => (d && typeof d === "object" && typeof (d as { msg?: unknown }).msg === "string"
        ? String((d as { msg: string }).msg).replace(/^Value error, /, "")
        : ""))
      .filter(Boolean);
    if (msgs.length) return msgs.join(" ");
  }
  return friendly("", status);
}

function friendly(text: string, status: number): string {
  if (status === 404) return "That item is gone. Reload the page to see the current list.";
  if (status === 401) return "You are signed out. Sign in again.";
  if (status === 502 || status === 503) return "The assistant profile is not available now. Try again soon.";
  if (text && status !== 502 && status !== 503) return text;
  return "The change did not save. Try again.";
}

async function call<T>(path: string, method: string, body?: unknown): Promise<T | null> {
  let res: Response;
  try {
    res = await fetch(`/api/auth/me/assistant-profile${path}`, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store",
    });
  } catch {
    throw new ProfileError(errorText("", 502), 0);
  }
  if (res.status === 204) return null;
  const data: unknown = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = data && typeof data === "object" ? (data as { detail?: unknown }).detail : undefined;
    throw new ProfileError(errorText(detail, res.status), res.status);
  }
  return data as T;
}

/** Fill the gaps in a stored profile, so a view never meets undefined. */
export function normalize(raw: Partial<Profile> | null | undefined): Profile {
  const interview = normalizeInterview(raw?.interview);
  const celebrations = normalizeCelebrations(raw?.celebrations);
  return {
    v: raw?.v ?? 1,
    learning: raw?.learning !== false,
    ...(interview ? { interview } : {}),
    ...(celebrations ? { celebrations } : {}),
    address: raw?.address ?? {},
    style: raw?.style ?? {},
    aliases: raw?.aliases ?? [],
    ...splitFacts(raw?.facts ?? []),
  };
}

/**
 * The stored list, split: the plain facts, and the concerns (PZ-55). The
 * gateway keeps both in one list. A concern goes only to "What I watch".
 */
function splitFacts(all: readonly (Fact | Concern)[]): { facts: Fact[]; concerns: Concern[] } {
  const facts: Fact[] = [];
  const concerns: Concern[] = [];
  for (const f of all) {
    if (f.kind === CONCERN) concerns.push(f as Concern);
    else facts.push(normalizeFact(f as Fact));
  }
  return { facts, concerns };
}

/** The facts and the concerns together, as the cap of 40 counts them. */
export function factCount(p: Pick<Profile, "facts" | "concerns">): number {
  return p.facts.length + p.concerns.length;
}

/** A fact keeps its `area` only when this build knows the area. */
function normalizeFact(f: Fact): Fact {
  if (f.area === undefined || AREA_IDS.includes(f.area)) return f;
  const { area: _unknown, ...rest } = f;
  return rest;
}

export async function fetchProfile(): Promise<Profile> {
  return normalize(await call<Partial<Profile>>("", "GET"));
}
export async function saveLearning(value: boolean): Promise<Profile> {
  return normalize(await call<Partial<Profile>>("", "PUT", { key: "learning", value }));
}
export async function saveAddress(value: Address): Promise<Profile> {
  return normalize(await call<Partial<Profile>>("", "PUT", { key: "address", value }));
}
export async function saveStyle(value: Style): Promise<Profile> {
  return normalize(await call<Partial<Profile>>("", "PUT", { key: "style", value }));
}
export async function saveCelebrations(value: Celebrations): Promise<Profile> {
  return normalize(await call<Partial<Profile>>("", "PUT", { key: "celebrations", value }));
}
export async function forgetAll(): Promise<Profile> {
  await call("", "DELETE");
  return EMPTY_PROFILE; // no `interview` key: the gateway clears it with the rest
}
/** "No thanks": the gateway sets `started_at` and marks no area. */
export const startInterview = () => call<Interview>("/interview", "POST");
/** Reset one area. The facts stay. */
export const resetArea = (id: InterviewAreaId) => call(`/interview/${encodeURIComponent(id)}`, "DELETE");
/** Reset the whole interview, so the offer can come again. The facts stay. */
export const resetInterview = () => call("/interview", "DELETE");
export const addFact = (text: string, kind: FactKind, area?: InterviewAreaId) =>
  call<Fact>("/facts", "POST", { text, kind, ...(area ? { area } : {}) });
export const patchFact = (id: string, patch: { text: string } | { kind: FactKind }) =>
  call<Fact>(`/facts/${encodeURIComponent(id)}`, "PATCH", patch);
export const deleteFact = (id: string) => call(`/facts/${encodeURIComponent(id)}`, "DELETE");
/** Change the text of a concern (PZ-55). The gateway takes the text only. */
export const patchConcern = (id: string, text: string) =>
  call<Concern>(`/facts/${encodeURIComponent(id)}`, "PATCH", { text });
/** Forget a concern: the one delete of a fact (PZ-55). */
export const deleteConcern = deleteFact;
export const addAlias = (alias: string, email: string) =>
  call<Alias>("/aliases", "POST", { alias, email });
export const patchAlias = (id: string, patch: { alias: string } | { email: string }) =>
  call<Alias>(`/aliases/${encodeURIComponent(id)}`, "PATCH", patch);
export const deleteAlias = (id: string) => call(`/aliases/${encodeURIComponent(id)}`, "DELETE");

/** Drop every key whose value is undefined, "" or an empty list. */
function compact<T extends object>(obj: T): T {
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(obj)) {
    if (v === undefined || v === null) continue;
    if (typeof v === "string" && v.trim() === "") continue;
    if (Array.isArray(v) && v.length === 0) continue;
    out[k] = typeof v === "string" ? v.trim() : v;
  }
  return out as T;
}

/** The new `address` value: the current one, the edit on top, cleared keys gone. */
export function mergeAddress(current: Address, edit: { [K in keyof Address]?: Address[K] | null | "" }): Address {
  return compact({ ...current, ...edit } as Address);
}

/** The new `style` value, built the same way. */
export function mergeStyle(current: Style, edit: { [K in keyof Style]?: Style[K] | null | "" }): Style {
  const next = { ...current, ...edit } as Style;
  // PZ-52: the two keys stay in step. `language` is the first tag of the list.
  // An edit of the list sets it. An edit of the lone `language` replaces the list.
  if ("languages" in edit) {
    const list = Array.isArray(edit.languages) ? edit.languages : [];
    next.languages = list;
    next.language = list[0];
  } else if ("language" in edit) {
    next.languages = typeof edit.language === "string" && edit.language.trim() ? [edit.language.trim()] : [];
  }
  const merged = compact(next);
  // No language, no mark: an emptied language leaves no orphan `language_fixed`.
  if (!merged.language) delete merged.language_fixed;
  return merged;
}

/** The languages of a style, most preferred first. An old style holds only `language`. */
export function styleLanguages(style: Style): string[] {
  if (style.languages && style.languages.length > 0) return style.languages;
  return style.language ? [style.language] : [];
}

/** The name of a language tag. A tag that the picker lacks (set in chat) shows bare. */
export function languageName(tag: string): string {
  return LANGUAGES[tag.toLowerCase()] ?? tag;
}

/** The list with the item at `from` moved to `to`. The same list when either is out of range. */
export function moveLanguage(list: readonly string[], from: number, to: number): string[] {
  if (from === to || from < 0 || to < 0 || from >= list.length || to >= list.length) return [...list];
  const next = [...list];
  const [one] = next.splice(from, 1);
  next.splice(to, 0, one);
  return next;
}

/** The list with `tag` added last. Unknown tags, repeats and a full list change nothing. */
export function addLanguage(list: readonly string[], tag: string): string[] {
  if (!(tag in LANGUAGES) || list.includes(tag) || list.length >= CAPS.languages) return [...list];
  return [...list, tag];
}

/** The list without the item at `index`. */
export function removeLanguage(list: readonly string[], index: number): string[] {
  return list.filter((_, i) => i !== index);
}

/** One row button that may take the focus after a change of the list. */
export interface LanguageFocus {
  tag: string;
  act: "up" | "down" | "remove";
}

/** After a remove: the same row if the save fails, else the next row, else the one before. */
export function focusAfterRemove(list: readonly string[], index: number): LanguageFocus[] {
  return [list[index], list[index + 1] ?? list[index - 1]]
    .filter((tag): tag is string => tag !== undefined)
    .map((tag) => ({ tag, act: "remove" }));
}

/**
 * The button that takes the focus. The first wanted row that the list holds
 * wins: its wanted button, or its first button that is not disabled. Null
 * when the list holds no wanted row.
 */
export function pickLanguageButton<
  B extends { dataset: { tag?: string; act?: string }; disabled: boolean },
>(buttons: readonly B[], wants: readonly LanguageFocus[]): B | null {
  for (const want of wants) {
    const row = buttons.filter((b) => b.dataset.tag === want.tag && !b.disabled);
    const hit = row.find((b) => b.dataset.act === want.act) ?? row[0];
    if (hit) return hit;
  }
  return null;
}

/** The picker languages that the list does not hold yet, in the picker order. */
export function languagesToAdd(list: readonly string[]): string[] {
  return Object.keys(LANGUAGES).filter((t) => !list.includes(t));
}

/**
 * The next value of a draft field when the server value or the reset epoch may
 * have changed. Null keeps the draft.
 *
 * A new epoch (Forget everything) always takes the server value. Otherwise a
 * draft that still equals the server value it started from follows the new
 * one, and a draft the member changed is theirs and stays.
 */
export function reconcileDraft(
  draft: string,
  seen: { server: string; epoch: number },
  server: string,
  epoch: number,
): string | null {
  if (epoch !== seen.epoch) return server;
  if (server === seen.server) return null;
  return draft === seen.server ? server : null;
}

/** The languages the picker offers, as BCP 47 tags the gateway accepts. */
export const LANGUAGES: Record<string, string> = {
  en: "English",
  hi: "Hindi",
  kn: "Kannada",
  ta: "Tamil",
  te: "Telugu",
  mr: "Marathi",
  bn: "Bengali",
  gu: "Gujarati",
  ml: "Malayalam",
};

/**
 * The name the assistant uses when the profile holds none (D-PZ-5): the
 * member's preferred name, then the first word of the display name. Null when
 * neither is known.
 */
export function fallbackAddress(
  preferred: string | null | undefined,
  display: string | null | undefined,
): { name: string; from: "preferred" | "display" } | null {
  const p = (preferred ?? "").trim();
  if (p) return { name: p, from: "preferred" };
  const first = (display ?? "").trim().split(/\s+/)[0];
  return first ? { name: first, from: "display" } : null;
}

/** True when a counter should warn: at or past 80% of its cap. */
export function nearCap(used: number, cap: number): boolean {
  return used >= Math.ceil(cap * 0.8);
}

/** The date part of a stored timestamp, or "" when it is absent or odd. */
export function shortDate(at: string | undefined): string {
  if (!at) return "";
  const m = /^(\d{4}-\d{2}-\d{2})/.exec(at);
  return m ? m[1] : "";
}

/** The words for a fact's source. Aliases carry no source (§4.2). */
export function sourceLabel(source: string | undefined): string {
  if (!source) return "";
  if (source === "settings") return "Added in Settings";
  if (source === "chat") return "Learned in chat";
  if (source === "whatsapp") return "Learned on WhatsApp";
  return `Source: ${source}`;
}

// ── The export (PZ-9) ─────────────────────────────────────────────────────

export const EXPORT_FORMATS = ["json", "text"] as const;
export type ExportFormat = (typeof EXPORT_FORMATS)[number];

/** The file name of each export, when the server names none. */
export const EXPORT_FALLBACK: Record<ExportFormat, string> = {
  json: "assistant-profile.json",
  text: "assistant-profile.txt",
};

/** The proxy path of one export. */
export function exportPath(format: ExportFormat): string {
  return `/api/auth/me/assistant-profile/export${format === "text" ? "?format=text" : ""}`;
}

/**
 * Fetch the member's own profile as a file. The bytes stay a `Blob`, and the
 * name is the server's, read off `Content-Disposition` (`src/lib/export.ts`).
 * A failed call throws a `ProfileError`, as every other call here does.
 */
export async function fetchExport(format: ExportFormat): Promise<{ body: Blob; filename: string }> {
  let res: Response;
  try {
    res = await fetch(exportPath(format), { cache: "no-store" });
  } catch {
    throw new ProfileError(errorText("", 502), 0);
  }
  if (!res.ok) {
    const data: unknown = await res.json().catch(() => null);
    const detail = data && typeof data === "object" ? (data as { detail?: unknown }).detail : undefined;
    throw new ProfileError(errorText(detail, res.status), res.status);
  }
  return {
    body: await res.blob(),
    filename: filenameFromDisposition(res.headers.get("content-disposition"), EXPORT_FALLBACK[format]),
  };
}

// ── Read as text (PZ-20a) ─────────────────────────────────────────────────

/** The proxy path of the block. It takes no query. */
export const BLOCK_PATH = "/api/auth/me/assistant-profile/block";

/** What the assistant reads about the member. `text` is "" for no profile. */
export interface ProfileBlock {
  enabled: boolean;
  text: string;
}

/**
 * Fetch the text that the assistant reads about the member. A failed call
 * throws a `ProfileError`, never an empty text, so a fault does not read as
 * "the assistant sees nothing".
 */
export async function fetchBlock(): Promise<ProfileBlock> {
  let res: Response;
  try {
    res = await fetch(BLOCK_PATH, { cache: "no-store" });
  } catch {
    throw new ProfileError(errorText("", 502), 0);
  }
  const data: unknown = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = data && typeof data === "object" ? (data as { detail?: unknown }).detail : undefined;
    throw new ProfileError(errorText(detail, res.status), res.status);
  }
  const d = data as { enabled?: unknown; text?: unknown } | null;
  if (!d || typeof d.enabled !== "boolean" || typeof d.text !== "string") {
    throw new ProfileError(errorText("", 502), 502);
  }
  return { enabled: d.enabled, text: d.text };
}

// ── Recent chats (PZ-35, `personalization.md` §15.5) ─────────────────────────

/** One chat summary, as the gateway lists it. Only the member sees it. */
export interface ChatSummary {
  id: string;
  title: string;
  /** The date of the chat, ISO, or null. */
  date: string | null;
  text: string;
  follow_ups: string[];
}

/** One page of summaries. `more` is true when the member has more than the page holds. */
export interface SummariesPage {
  summaries: ChatSummary[];
  more: boolean;
}

/**
 * What the profile read says about summaries: `enabled` is the flag of the
 * organization (`summaries_enabled`), and `keep` is the switch of the member
 * (`apps.chat.summaries`, on by default). Neither is part of the stored
 * profile, so the pane holds them apart from `Profile`.
 */
export interface SummaryGate {
  enabled: boolean;
  keep: boolean;
}

export function summaryGate(raw: unknown): SummaryGate {
  const r = (raw && typeof raw === "object" ? raw : {}) as {
    summaries_enabled?: unknown;
    apps?: { chat?: { summaries?: unknown } };
  };
  return { enabled: r.summaries_enabled === true, keep: r.apps?.chat?.summaries !== false };
}

/** The profile and the summary gate, from the one GET. */
export async function fetchProfileAndGate(): Promise<{
  profile: Profile;
  gate: SummaryGate;
  celebrations: CelebrationsGate;
  concerns: boolean;
  voiceLanguage: VoiceLanguage;
}> {
  const raw = await call<Partial<Profile>>("", "GET");
  return {
    profile: normalize(raw),
    gate: summaryGate(raw),
    celebrations: celebrationsGate(raw),
    concerns: concernsGate(raw),
    voiceLanguage: voiceLanguage(raw),
  };
}

/**
 * The language the member speaks to the chat microphone (VLANG-1,
 * `apps.chat.voice_language`). A closed list, as the gateway holds it
 * (`acb_common.assistant_profile.VOICE_LANGUAGES`). `auto` lets the speech
 * service detect it. `hinglish` is Hindi in Roman letters.
 */
export const VOICE_LANGUAGES = [
  "auto",
  "en-IN",
  "hi-IN",
  "hinglish",
  "ta-IN",
  "te-IN",
  "bn-IN",
  "mr-IN",
  "kn-IN",
  "ml-IN",
  "gu-IN",
  "pa-IN",
] as const;
export type VoiceLanguage = (typeof VOICE_LANGUAGES)[number];

/** The plain label of each value, as the member reads it. */
export const VOICE_LANGUAGE_LABELS: Record<VoiceLanguage, string> = {
  auto: "Auto: detect it for me",
  "en-IN": "English (India)",
  "hi-IN": "Hindi (हिंदी)",
  hinglish: "Hinglish (Hindi in English letters)",
  "ta-IN": "Tamil (தமிழ்)",
  "te-IN": "Telugu (తెలుగు)",
  "bn-IN": "Bengali (বাংলা)",
  "mr-IN": "Marathi (मराठी)",
  "kn-IN": "Kannada (ಕನ್ನಡ)",
  "ml-IN": "Malayalam (മലയാളം)",
  "gu-IN": "Gujarati (ગુજરાતી)",
  "pa-IN": "Punjabi (ਪੰਜਾਬੀ)",
};

/** The voice language of a profile read. A missing or unknown value is `auto`. */
export function voiceLanguage(raw: unknown): VoiceLanguage {
  const v = (raw as { apps?: { chat?: { voice_language?: unknown } } } | null)?.apps?.chat
    ?.voice_language;
  return typeof v === "string" && (VOICE_LANGUAGES as readonly string[]).includes(v)
    ? (v as VoiceLanguage)
    : "auto";
}

/** The row "Voice input language". Forget keeps it, as it keeps the other app settings. */
export const saveVoiceLanguage = (value: VoiceLanguage) =>
  call("", "PUT", { key: "apps", value: { chat: { voice_language: value } } });

/** The switch "Keep chat summaries". Forget keeps it. */
export const saveKeepSummaries = (value: boolean) =>
  call("", "PUT", { key: "apps", value: { chat: { summaries: value } } });

/** The list. A fault throws a `ProfileError`, never an empty list. */
export async function fetchSummaries(): Promise<SummariesPage> {
  const d = await call<Partial<SummariesPage>>("/summaries", "GET");
  if (!d || !Array.isArray(d.summaries)) throw new ProfileError(errorText("", 502), 502);
  return { summaries: d.summaries, more: d.more === true };
}
export const deleteSummary = (id: string) => call(`/summaries/${encodeURIComponent(id)}`, "DELETE");
export const deleteAllSummaries = () => call("/summaries", "DELETE");

/** The link that opens one chat (the chat app's `open-chat` action). */
export function chatHref(id: string): string {
  return `/chat?do=open-chat&fill.session=${encodeURIComponent(id)}`;
}

/** The words of the confirm of Delete one. */
export const DELETE_ONE_BODY =
  "If you keep chatting in this chat, a new one can appear. You cannot undo this.";

/** The words of the confirm of Delete all. They name the count. */
export function deleteAllBody(page: SummariesPage): string {
  return `This deletes all ${summaryCount(page)} chat summaries. The chats stay. If you keep chatting, new summaries can appear. To stop them, turn off Keep chat summaries. You cannot undo this.`;
}

/** The count in the confirm of Delete all. A full page may hide more, so it says so. */
export function summaryCount(page: SummariesPage): string {
  const n = page.summaries.length;
  return page.more ? `${n} or more` : String(n);
}

// ── The interview list (PZ-27) ────────────────────────────────────────────

/** The profile with one area back to open. The facts stay. */
export function withoutArea(p: Profile, id: InterviewAreaId): Profile {
  if (!p.interview) return p;
  const { [id]: _gone, ...areas } = p.interview.areas;
  return { ...p, interview: { ...p.interview, areas } };
}

/** The profile with no interview, so the offer can come again. The facts stay. */
export function withoutInterview(p: Profile): Profile {
  const { interview: _gone, ...rest } = p;
  return rest;
}

/** What the list shows for one area: its label and the state words. */
export const STATE_LABELS: Record<InterviewState | "open", string> = {
  open: "Not asked yet",
  asked: "Asked",
  answered: "Answered",
  skipped: "Skipped",
  never: "Stopped asking",
};
