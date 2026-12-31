/**
 * The words and the rows of an app request card (WS-MCP MCP-P1b-1).
 *
 * Spec: `project-docs/specs/external_agent_access.md` §19.5 ("The card") and
 * the decision D8 of the MCP-P1b audit. An outside agent, or a Studio write,
 * asks the member to approve ONE change. The gateway stores the exact call
 * (`gateway/app_requests.py`), and `components/AppRequestCard.tsx` draws it.
 *
 * Two kinds of text, and the card keeps them apart:
 *
 * - **The server's frame.** The title, the class line, the client and the
 *   expiry come from the server: the manifest and the curated client label.
 * - **The agent's values.** Each value of the call is text that the agent
 *   wrote. The card draws each one as plain text, under {@link AGENT_TEXT_MARK},
 *   and shows all of it. The server refuses a call that is too large to show
 *   (413), so the card never cuts a value.
 *
 * A Studio request reads in words: `lib/appRequestChange.ts` makes that part from the rows of this file (task 6727).
 *
 * Pure: no fetch and no DOM. Fence: `components/AppRequestCard.test.ts`.
 */

import { money } from "@/app/crm/lib/format";
import { MATRIX_FLAG_OPTIONS, flagsOf } from "@/app/projects/lib/matrix";
import { withoutBidi } from "@/lib/bidi";
import { fieldSpec } from "@/lib/cardFields";

/** The states of a request, as the gateway reads them. */
export type AppRequestState = "awaiting" | "approved" | "declined" | "done" | "refused" | "expired" | "unknown";

export type AppRequestDecision = "approve" | "decline";

/** The stored call: the exact change that runs after an approve. */
export interface AppRequestCall {
  method?: string;
  template?: string;
  path?: string;
  query?: [string, string][];
  body?: unknown;
  if_match?: string | null;
}

/**
 * STU-FILE Q3 (slice 9, task 5777). One file of a Studio write, as the gateway describes it (`invoke._ask_files`):
 * the key of its field and its change. `add` holds the name of the staged upload, the name of the file that the
 * member picked, so the card shows it as a value under the mark, never in the title. `keep` is a file that the
 * record already holds, `remove` a file that the write takes out, and `unknown` an id that the claim refuses.
 * No entry holds an id.
 */
export interface AppRequestFile {
  field: string;
  change: "add" | "keep" | "remove" | "unknown";
  name?: string;
  /** The key of the lines field and the place of the line from 1, for a file of a line of the save (review P2-2). */
  list?: string;
  line?: number;
}

/** STU-FILE Q3 (D8 rule 1). The server words of each change of a file that is not an added file. */
export const FILE_CHANGE_WORDS: Readonly<Record<Exclude<AppRequestFile["change"], "add">, string>> = Object.freeze({
  keep: "A file that the record holds",
  remove: "Removes a file",
  unknown: "A file that you did not upload to this field. The change will be refused",
});
/** STU-FILE Q3 (verifier P2-B). The word before the name of a removed file. */
export const REMOVES_WORD = "Removes";
/** STU-FILE Q3 (verifier P2-B). The line of a card whose change the gateway will refuse, shown before Approve. */
export const REFUSED_FILE_LINE = "This change will be refused: it names a file that you did not upload to this field.";

/**
 * STU-FILE Q3 (verifier P2-B). One bullet of a file row. `words` are server words, drawn muted. `name` is the name
 * of a file, a value that the member picked, drawn as a value.
 */
export interface FileItem {
  words?: string;
  name?: string;
}

/** Task 6775. The place of a field: of the record, or of the line `line` (from 1) of the lines field `list`. */
export interface AppRequestPlace {
  field: string;
  list?: string;
  line?: number;
}

/**
 * Task 6775. What the gateway knows of the fields of a Studio write (`invoke._ask_fields`), from the stored object and
 * never from the caller. `types` has one entry for each field, and `list` names the lines field of a field of a line.
 * `names` holds the name of each linked record in the order of the value, or null, and no id. `blanks` are the blank
 * texts that the store reads as no change. An older card has none of it.
 */
export interface AppRequestFields {
  types: { field: string; type: string; list?: string; min?: number; max?: number }[];
  names?: (AppRequestPlace & { names: (string | null)[] })[];
  blanks?: AppRequestPlace[];
}

/** The server's words for the card. */
export interface AppRequestCardWords {
  app_name?: string;
  title?: string;
  class_line?: string;
  client?: string;
  /** STU-FILE Q3. The files that the write attaches. Absent on each other card. */
  files?: AppRequestFile[];
  /** Task 6775. The types, the names and the blanks of the fields. Absent on an older card and on each other card. */
  fields?: AppRequestFields;
  /** BRAIN-8c. What a Studio app changes in the CRM or in Projects, by name. Absent on each other card. */
  change?: AppRequestChange;
}

/** BRAIN-8c. A value of the card: a value of the call, or a name of a record. */
export type ChangeValue = string | number | boolean | null;

/**
 * BRAIN-8c. The change that a card shows in place of the raw call, as the gateway reads it with the access of the
 * member (`core_write.prepare`). Each name and each value is text of a record or of the app, so each one is a value
 * under the mark, and never a part of the title. `cut` and `old_cut` say that the gateway cut a long text of a
 * RECORD. A new value is never cut: the gateway opens no card for a call that is too large to show.
 */
export interface AppRequestChange {
  kind: "update" | "create";
  place: {
    label: string;
    name: string;
    cut?: boolean;
    /** Each parent of a project, from the top. Two projects can have one name, and the path tells them apart. */
    path?: { level: string; name: string; cut?: boolean }[];
    /** The project has a parent that the member may not see. It is never named. */
    hidden?: boolean;
    /** The path is longer than the card shows. */
    more?: boolean;
    /** More of the project: shared or personal, its lead, who made it and when. */
    facts?: { label: string; value: string }[];
  };
  /** `unit` and `old_unit` are the currency of an amount. */
  rows: {
    key: string; label: string; new: ChangeValue; old?: ChangeValue; old_cut?: boolean; unit?: string; old_unit?: string;
  }[];
  /** Sentences of the server: what the app does by itself with this change. */
  notes?: string[];
}

/** One request, as `GET /agent-access/requests` gives it. */
export interface AppRequest {
  request_id: string;
  run_id: string;
  state: AppRequestState;
  decision: AppRequestDecision | null;
  source: "mcp" | "studio" | null;
  app: string;
  subject: string | null;
  op: string | null;
  class: "B" | "C" | null;
  client_via: string | null;
  card: AppRequestCardWords;
  call: AppRequestCall;
  expires_at: string | null;
  created_at: string | null;
  decided_at: string | null;
}

/** The mark over each value that the agent wrote (D8 rule 2). */
export const AGENT_TEXT_MARK = "Text from the agent. Check it.";

/**
 * Who asks, as the host of the card knows it (STU-L1d D3, task 4879). The data of a
 * request cannot tell a screen from an agent: every Studio request has the stamp
 * `studio:door`. So the host says it. Only the cell of a screen (`CodeScreenCell`,
 * through `useScreenAsk`) passes `app`. Each other host passes nothing and keeps `agent`.
 */
export type RequestAsker = "agent" | "app";

/** The mark over each value that the screen of an app wrote (STU-L1d D3). */
export const APP_TEXT_MARK = "Text from the app. Check it.";

/** The icon beside the mark: the Bot for an agent, the Studio app icon (`nav.ts`) for an app. */
export const ASKER_ICON: Readonly<Record<RequestAsker, string>> = Object.freeze({ agent: "Bot", app: "Hammer" });

/** The mark over the values, by who asks. */
export function askerMark(asker: RequestAsker = "agent"): string {
  return asker === "app" ? APP_TEXT_MARK : AGENT_TEXT_MARK;
}

/** The title row of the card. The same word as the chat's approval card. */
export const REQUEST_TITLE = "Approval";

/** The line of a request that waits. */
export const REQUEST_HINT = "Nothing changes until you approve.";

/** One row of the payload: a label in product words and a value as text. */
export interface PayloadRow {
  key: string;
  label: string;
  value: string;
  /** STU-FILE Q3. The bullets of a file row: one for each file. `value` holds the same lines as text. */
  items?: FileItem[];
  /** BRAIN-8c. The value of the record now, for a row that changes a value. */
  old?: string;
  /** BRAIN-8c. Server words under the value: a text of the record that the gateway cut. */
  hint?: string;
}

/** BRAIN-8c. The words of a value of a record that is empty now. */
export const EMPTY_WORD = "Empty";
/** BRAIN-8c. The line under a name or an old value that is too long to show whole. */
export const CUT_NAME_LINE = "This name is longer. Only its start shows here.";
export const CUT_OLD_LINE = "The old text is longer. Only its start shows here.";
/** BRAIN-8c. The states of a change that did not land, or that nobody knows. The card then promises no effect. */
export const NO_EFFECT_STATES: ReadonlySet<AppRequestState> = new Set(["refused", "unknown"]);
/** BRAIN-8c. The line of a card that puts text into a project (the accepted risk of the row). */
export const PROJECT_READERS_LINE = "Each person who can open this project can read this text.";

/** BRAIN-8c. The words of each level of a parent, and of a parent that the member may not see. */
export const LEVEL_WORDS: Readonly<Record<string, string>> = Object.freeze({
  space: "Space", folder: "Folder", project: "Project", subproject: "Subproject",
});
export const HIDDEN_PARENT_LINE = "A space or a project that you cannot open";
export const MORE_PARENTS_LINE = "More levels above. This card does not show them";

const isValue = (v: unknown): v is ChangeValue =>
  v === null || typeof v === "string" || typeof v === "number" || typeof v === "boolean";

/** BRAIN-8c. The change of a card when it has the right shape, or null. The card then shows the raw call. */
export function cardChange(request: Pick<AppRequest, "source" | "card">): AppRequestChange | null {
  const c: unknown = request.card.change;
  if (request.source !== "studio" || !c || typeof c !== "object") return null;
  const { kind, place, rows, notes } = c as Partial<AppRequestChange>;
  if (kind !== "update" && kind !== "create") return null;
  if (!place || typeof place.label !== "string" || typeof place.name !== "string") return null;
  if (!Array.isArray(rows) || rows.length === 0) return null;
  const isPart = (p: unknown, ...keys: string[]) =>
    !!p && typeof p === "object" && keys.every((k) => typeof (p as Record<string, unknown>)[k] === "string");
  const isList = (v: unknown, ...keys: string[]) => v === undefined || (Array.isArray(v) && v.every((p) => isPart(p, ...keys)));
  if (!isList(place.path, "level", "name") || !isList(place.facts, "label", "value")) return null;
  if (notes !== undefined && !(Array.isArray(notes) && notes.every((n) => typeof n === "string"))) return null;
  const isUnit = (v: unknown) => v === undefined || typeof v === "string";
  const whole = rows.every((r) => !!r && typeof r.key === "string" && typeof r.label === "string" && isValue(r.new)
    && (r.old === undefined || isValue(r.old)) && isUnit(r.unit) && isUnit(r.old_unit));
  return whole ? { kind, place, rows, ...(notes ? { notes } : {}) } : null;
}

/** A date with a time and its zone. The gateway takes no time without one. */
const INSTANT = /^\d{4}-\d{2}-\d{2}[T ].*(?:Z|[+-]\d{2}:?\d{2}(?::?\d{2})?)$/i;

/**
 * BRAIN-8c. A date with a time as the member reads it, in `zone`, with the year and the name of the zone. An approval
 * must say the exact moment, so the seconds show when there are some.
 */
export function instantWords(iso: string, zone?: string): string | null {
  const ms = INSTANT.test(iso) ? Date.parse(iso.replace(" ", "T")) : Number.NaN;
  if (Number.isNaN(ms)) return null;
  return new Intl.DateTimeFormat(undefined, {
    timeZone: zone, weekday: "short", day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit",
    ...(ms % 60_000 === 0 ? {} : { second: "2-digit" as const }), timeZoneName: "long",
  }).format(new Date(ms));
}

/** One value of a change in the words of its app: the money of the CRM, and the Important flag of Projects. */
function changeText(key: string, v: ChangeValue | undefined, unit?: string, zone?: string): string {
  if (v === null || v === undefined || v === "") return EMPTY_WORD;
  if (key === "amount" && typeof v === "number" && unit) return withoutBidi(money(v, unit, true));
  if (key === "importance" && typeof v === "number") {
    const flags = flagsOf({ importance: v, leveraged: false });
    return MATRIX_FLAG_OPTIONS.find((o) => o.value === flags)?.label ?? valueText(v);
  }
  if (key === "due_at" && typeof v === "string") return instantWords(v, zone) ?? valueText(v);
  return valueText(v);
}

/** BRAIN-8c. Where a project is: one line for each parent, so a name cannot draw a path of its own. */
function pathRow(place: AppRequestChange["place"]): PayloadRow[] {
  const items: FileItem[] = (place.path ?? []).map((p) => ({ words: LEVEL_WORDS[p.level] ?? "Project", name: withoutBidi(p.name) + (p.cut === true ? "…" : "") }));
  if (place.hidden === true) items.unshift({ words: HIDDEN_PARENT_LINE });
  if (place.more === true) items.unshift({ words: MORE_PARENTS_LINE });
  if (items.length === 0) return [];
  return [{ key: "place:path", label: "Inside", items, value: items.map((i) => [i.words, i.name].filter(Boolean).join(" ")).join("\n") }];
}

/** BRAIN-8c. The rows of a change: the deal or the project by name, then each value, with the old one first. A time shows in `zone`. */
export function changeRows(change: AppRequestChange, zone?: string): PayloadRow[] {
  const { place } = change;
  return [
    { key: "place", label: place.label, value: valueText(place.name), ...(place.cut === true ? { hint: CUT_NAME_LINE } : {}) },
    ...pathRow(place),
    ...(place.facts ?? []).map((f): PayloadRow => ({ key: `place:${f.label}`, label: f.label, value: valueText(f.value) })),
    ...change.rows.map((r): PayloadRow => ({
      key: `change:${r.key}`, label: r.label, value: changeText(r.key, r.new, r.unit, zone),
      ...(change.kind === "update" ? { old: changeText(r.key, r.old, r.old_unit, zone) } : {}),
      ...(r.old_cut === true ? { hint: CUT_OLD_LINE } : {}),
    })),
  ];
}

/** A row of files: `fileRows` always gives the bullets. */
export interface FileRow extends PayloadRow {
  items: FileItem[];
}

/**
 * A value as plain text, whole. A string stays as the agent wrote it, less
 * each bidi control (`lib/bidi.ts`, fix round 1): an override in agent text
 * can make "invoice<RLO>fdp.exe" read as "invoiceexe.pdf".
 */
export function valueText(value: unknown): string {
  if (value === null || value === undefined) return "None";
  if (typeof value === "string") return withoutBidi(value);
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  return withoutBidi(JSON.stringify(value, null, 2));
}

/** The labels of the rows of the frame. A field of the agent never takes one. */
export const FRAME_LABELS: ReadonlySet<string> = new Set(["target", "version"]);

/**
 * The label of one field of the agent (review P3-3). It is the field's product
 * word, unless that word is the label of a row of the frame: a field named
 * `target` or `version` reads `Field "target"`, so it cannot pass for the
 * real Target or Version of the call.
 */
function fieldLabel(rawKey: string): string {
  const key = withoutBidi(rawKey);
  // A second guard (re-review P1): `fieldSpec` reads own keys only, and a
  // label that is not text still falls back to the key, so a row never throws.
  const spec: { label?: unknown } = fieldSpec(key);
  const label = typeof spec.label === "string" && spec.label.trim() ? spec.label : key;
  return FRAME_LABELS.has(label.trim().toLowerCase()) ? `Field "${key}"` : label;
}

/** STU-FILE Q3. The files of a card that have the right shape. Any other entry is dropped. */
export function cardFiles(files: unknown): AppRequestFile[] {
  if (!Array.isArray(files)) return [];
  return files.filter((f): f is AppRequestFile => {
    if (!f || typeof f !== "object") return false;
    const e = f as AppRequestFile;
    if (typeof e.field !== "string") return false;
    // A file of a line names both parts, or the entry has no place to show.
    if ((e.list === undefined) !== (e.line === undefined)) return false;
    if (e.list !== undefined && (typeof e.list !== "string" || !Number.isInteger(e.line) || (e.line as number) < 1)) return false;
    if (e.change === "add") return typeof e.name === "string";
    return e.change === "keep" || e.change === "remove" || e.change === "unknown";
  });
}

/** STU-FILE Q3 (D8 rule 1, verifier P2-B). One bullet for each file of a field. */
export function fileItems(files: readonly AppRequestFile[]): FileItem[] {
  return files.map((f): FileItem => {
    if (f.change === "add") return { name: withoutBidi(f.name ?? "") };
    if (f.change === "remove" && typeof f.name === "string" && f.name) return { words: REMOVES_WORD, name: withoutBidi(f.name) };
    return { words: FILE_CHANGE_WORDS[f.change] };
  });
}

/** The bullets as text, one line each. */
function itemsText(items: readonly FileItem[]): string {
  return items.map((i) => [i.words, i.name].filter(Boolean).join(" ")).join("\n");
}

/** STU-FILE Q3 (verifier P2-B). True when the card names a file that the claim will refuse. */
export function refusedFiles(request: Pick<AppRequest, "card">): boolean {
  return cardFiles(request.card.files).some((f) => f.change === "unknown");
}

/** `data` with each key of `drop` taken out. */
function without(data: Record<string, unknown>, drop: ReadonlySet<string>): Record<string, unknown> {
  return Object.fromEntries(Object.entries(data).filter(([k]) => !drop.has(k)));
}

/** STU-FILE Q3 (review P2-2). `data` with no file value of the lines that `named` holds: each shows as a row of its own. */
function withoutLineFiles(data: Record<string, unknown>, named: readonly AppRequestFile[]): Record<string, unknown> {
  const out = { ...data };
  for (const f of named) {
    if (f.list === undefined || f.line === undefined || !Object.hasOwn(out, f.list)) continue;
    const list = out[f.list];
    if (!Array.isArray(list)) continue;
    out[f.list] = list.map((line: unknown, i: number): unknown => {
      const inner = line && typeof line === "object" ? (line as { data?: unknown }).data : undefined;
      if (i !== (f.line as number) - 1 || !inner || typeof inner !== "object" || Array.isArray(inner)) return line;
      return { ...(line as object), data: without(inner as Record<string, unknown>, new Set([f.field])) };
    });
  }
  return out;
}

/** STU-FILE Q3. `data` as the card may show it: with no value of a file field that `named` holds, of the record or of a line. */
export function shownData(data: Record<string, unknown>, named: readonly AppRequestFile[]): Record<string, unknown> {
  return withoutLineFiles(without(data, new Set(named.filter((f) => f.list === undefined).map((f) => f.field))), named);
}

/** The files of a card by their row: one row for each field of the record, and one for each field of a line. */
export function fileRows(named: readonly AppRequestFile[]): FileRow[] {
  const groups = new Map<string, AppRequestFile[]>();
  for (const f of named) {
    const key = f.list === undefined ? `file:${withoutBidi(f.field)}` : `file:${withoutBidi(f.list)}:${f.line}:${withoutBidi(f.field)}`;
    groups.set(key, [...(groups.get(key) ?? []), f]);
  }
  return [...groups].map(([key, files]) => {
    const { field, list, line } = files[0];
    const items = fileItems(files);
    const label = list === undefined ? fieldLabel(field) : `${fieldLabel(list)}, line ${line}: ${fieldLabel(field)}`;
    return { key, label, value: itemsText(items), items };
  });
}

/**
 * The rows of the call, in a fixed order: the target, each query pair, the
 * version, then each field of the body. Every value shows, whole.
 *
 * Each row of the agent has a key of its own kind (`query:<key>`,
 * `body:<key>`), so no field can share the key of the `target` or `if_match`
 * row of the frame (review P3-3).
 *
 * STU-FILE Q3 (slice 9, D8 rule 1). With `files`, each file field of the write keeps a row of its own,
 * `file:<field>`, with the label of the field. Its value has one line for each file: the name of an added
 * file, "A file that the record holds", "Removes a file", or the words of a file that the claim refuses. So the
 * member sees each change, and never a file id. The value of the field leaves the `data` row. A `data` row that
 * holds nothing else goes. A file of a line of the save (C13, review P2-2) has the row
 * `file:<list>:<place>:<field>`, and its value leaves that line of the `data` row.
 *
 * `asText` words a value of the body. A Studio card passes `exactText`, for a very deep value (task 6727).
 */
export function payloadRows(
  call: AppRequestCall, files?: readonly AppRequestFile[] | null, asText: (value: unknown) => string = valueText,
): PayloadRow[] {
  const named = cardFiles(files);
  const rows: PayloadRow[] = [];
  if (call.path) {
    rows.push({ key: "target", label: "Target", value: valueText(`${call.method ?? ""} ${call.path}`.trim()) });
  }
  for (const [key, value] of call.query ?? []) {
    rows.push({ key: `query:${withoutBidi(key)}`, label: fieldLabel(key), value: valueText(value) });
  }
  // For a Studio change, `if_match` is the stamp of the record that the ask read. The spend checks it, and a member
  // cannot act on it. So the readable part leaves it out, and the fold with the exact values shows it (task 6727).
  if (call.if_match) rows.push({ key: "if_match", label: "Version", value: valueText(call.if_match) });
  const body = call.body;
  if (body && typeof body === "object" && !Array.isArray(body)) {
    for (const [key, raw] of Object.entries(body as Record<string, unknown>)) {
      let value = raw;
      if (key === "data" && named.length && raw && typeof raw === "object" && !Array.isArray(raw)) {
        value = shownData(raw as Record<string, unknown>, named);
        if (Object.keys(value as Record<string, unknown>).length === 0) continue;
      }
      rows.push({ key: `body:${withoutBidi(key)}`, label: fieldLabel(key), value: asText(value) });
    }
  } else if (body !== undefined && body !== null) {
    rows.push({ key: "body", label: "Body", value: asText(body) });
  }
  return [...rows, ...fileRows(named)];
}

/** The host of a client stamp, `mcp:claude.ai:claude-code` → `claude.ai`.
 *  The rule of `agent_oauth.client_host`. */
export function clientHost(via: string | null | undefined): string {
  const body = (via ?? "").trim().toLowerCase().replace(/^mcp:/, "");
  if (!body || body.startsWith("studio:")) return "";
  return body.split(":").length > 2 ? body : body.split(":")[0];
}

/** Who asks: the curated label, and the verified host beside it. */
export function askerText(request: Pick<AppRequest, "card" | "client_via">): string {
  const label = request.card.client || "An agent";
  const host = clientHost(request.client_via);
  return host && host !== label.toLowerCase() ? `${label} · ${host}` : label;
}

/** BRAIN-8c. The line under the title of a core write. */
export const CORE_ASK_LINE = "An app asks for this change.";

/** BRAIN-8c. The name of the app that asks for a core write, as a value under the mark. */
export function askingAppRow(request: Pick<AppRequest, "card">): PayloadRow[] {
  const name = request.card.app_name;
  return typeof name === "string" && name ? [{ key: "app", label: "App", value: withoutBidi(name) }] : [];
}

/** The line under the title: who asks to change which app. A screen reads "This app asks to change …" (STU-L1d D3). */
export function askLine(request: Pick<AppRequest, "card" | "client_via" | "app">, asker: RequestAsker = "agent"): string {
  // BRAIN-8c: a core write changes the CRM or Projects, and `app_name` is the app that asks. The owner of the app
  // writes that name, so it never stands in this line of the server. It is a row under the mark (`askingAppRow`).
  if (request.card.change) return CORE_ASK_LINE;
  const who = asker === "app" ? "This app" : askerText(request);
  return `${who} asks to change ${request.card.app_name || request.app}.`;
}

const STATE_WORDS: Record<AppRequestState, string> = {
  awaiting: "Waiting for you",
  approved: "Approved",
  declined: "Declined",
  done: "Done",
  refused: "Not saved",
  expired: "Expired",
  unknown: "Not known",
};

/** The state as a member reads it. */
export function stateWords(state: AppRequestState): string {
  // An own key only: the state comes over the wire (re-review P1).
  return Object.hasOwn(STATE_WORDS, state) ? STATE_WORDS[state] : String(state);
}

const EXPIRY: Intl.DateTimeFormatOptions = {
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
};

/** True when the request is past its expiry at *now*. A stamp that does not
 *  parse reads as expired, so the card never offers Approve for it. */
export function isExpired(expiresAt: string | null | undefined, now: number): boolean {
  const at = Date.parse(expiresAt ?? "");
  return Number.isNaN(at) || at <= now;
}

/** "Expires 5 Nov, 14:30" in `zone`, or "Expired". Default: the zone of the browser. */
export function expiryText(expiresAt: string | null | undefined, now: number, zone?: string): string {
  if (isExpired(expiresAt, now)) return "Expired";
  return `Expires ${new Intl.DateTimeFormat(undefined, { ...EXPIRY, timeZone: zone }).format(new Date(Date.parse(expiresAt as string)))}`;
}

/** The member may approve or decline: the request waits and is live. */
export function canDecide(request: Pick<AppRequest, "state" | "expires_at">, now: number): boolean {
  return request.state === "awaiting" && !isExpired(request.expires_at, now);
}
