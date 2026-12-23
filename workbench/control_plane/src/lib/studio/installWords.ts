/**
 * The plain words of the install dialog (STU-UX-1, task 5592), dark behind
 * `NEXT_PUBLIC_STUDIO_INSTALL_WORDS` (STU-LAND, task 5554, `installWordsFlag.ts`).
 *
 * `plainSummaryOf` says what an app asks in six plain rows. `sectionsOf` gives the
 * detail of the raw terms in words a person reads. With the flag off, the install
 * screen draws the rows of `installConsent.ts`, as before. This module walks the
 * same answer, and holds NO list of capabilities: a new key of the answer is a new
 * section of the detail. The Python twin of `plainSummaryOf` is `_plain_rows` in
 * `acb_skills/studio_tools.py`. Both fences read the one case in `tests/fixtures/install_words_cases.json`.
 *
 * Pure of React. Fence: `installWords.test.ts` and `InstallWords.test.tsx`.
 */
import { providerLabel } from "@/app/integrations/lib/providerLabel";

import {
  type ConsentAnswer, type ConsentLine, type ConsentSection, actionOf, humanKey, sectionsOf as rawSectionsOf,
} from "./installConsent";

const isObject = (v: unknown): v is Record<string, unknown> =>
  !!v && typeof v === "object" && !Array.isArray(v);

/** Headings of the detail, for the keys that the gateway sends today. A key that is not here uses its own name. */
const LABELS: Record<string, string> = {
  reads: "Records it reads",
  writes: "Records it changes",
  links: "Records of other apps it reads",
  sends: "What it sends",
  connections: "Accounts it connects to",
  viewers: "Who sees it",
  knowledge: "Knowledge it reads",
  hooks: "Parts it adds to other apps",
  runtime: "Extra code",
  sensitive_fields: "Private fields",
  unclassified: "Other parts",
  shapes: "Rules and layout",
  run_as: "Who it runs as",
};

/** What a section says when the answer holds nothing for it. */
const EMPTY: Record<string, string> = {
  sensitive_fields: "No field of this app is marked private.",
  run_as: "Each person uses it with their own access.",
};
const EMPTY_LINE = "None";

/** The one line of the rules and layout in the plain summary. The detail holds the whole text. */
export const SHAPES_LINE = "The exact rules, fields and layout are part of what you approve.";

/** The name of a thing of the app in words: "ticket_reply" gives "ticket reply". */
export const humanName = (name: string): string => name.replace(/[_-]+/g, " ").trim();
const sentenceCase = (s: string): string => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);

/** What an operation does, in words. */
const OP_WORDS: Record<string, string> = {
  list: "look through",
  get: "open",
  create: "add",
  update: "edit",
  delete: "remove",
  aggregate: "count",
  tree: "look through",
  history: "see the history of",
  render: "make a document from",
  runs: "see the runs of",
};
const opWord = (op: string): string => OP_WORDS[op] ?? humanName(op);

/** Words for the inner keys of the answer that a person would not read as they are. */
const KEY_WORDS: Record<string, string> = {
  kind: "Type", packages: "Libraries", as: "Account", name: "Name", ops: "Allowed", roles: "Roles", open: "Open to everyone",
  restricted: "Some roles only", access: "Access", providers: "Services", mcp_servers: "Tool servers", needs: "Needs",
  unknown: "Not understood", contributes: "Adds", extends: "Builds on", slots: "Slots", overrides: "Replaces",
  integrations: "Sends through", mcp_tools: "Tools of other services", workflows: "Workflows", logic: "Logic",
  door_ops: "Actions of other apps", app_workflows: "Its own workflows", scopes: "Permissions",
};
const wordKey = (k: string): string => KEY_WORDS[k] ?? humanKey(k);

export const labelOf = (key: string): string => LABELS[key] ?? humanKey(key);
export const emptyLineOf = (key: string): string => EMPTY[key] ?? EMPTY_LINE;

function isEmpty(v: unknown): boolean {
  if (v === null || v === undefined || v === "") return true;
  if (Array.isArray(v)) return v.every(isEmpty);
  if (isObject(v)) return Object.values(v).every(isEmpty);
  return false;
}

/** One value as one string. A list joins with commas, and a nested map reads `key: value`. */
function inline(v: unknown): string {
  if (Array.isArray(v)) return v.filter((x) => !isEmpty(x)).map(inline).join(", ");
  if (isObject(v)) {
    return Object.entries(v).filter(([, x]) => !isEmpty(x))
      .map(([k, x]) => `${KEY_WORDS[k] ?? humanName(k)}: ${isObject(x) ? `(${inline(x)})` : inline(x)}`).join(", ");
  }
  return humanName(String(v));
}

/** A row of a list. A row that names itself (`object` or `name`) leads with that name, and its operations read as words. */
function rowLine(row: unknown): ConsentLine {
  if (!isObject(row)) return { lead: null, text: inline(row) };
  const lead = typeof row.object === "string" ? "object" : typeof row.name === "string" ? "name" : null;
  if (!lead) return { lead: null, text: inline(row) };
  const { [lead]: name, ops, ...rest } = row;
  const opsText = Array.isArray(ops) ? ops.filter((o): o is string => typeof o === "string").map(opWord).join(", ") : "";
  const more = inline(rest);
  return { lead: humanName(name as string), text: [opsText, more].filter(Boolean).join(", ") };
}

/** The lines of one value of the answer. An empty value gives no line. */
export function linesOf(v: unknown): ConsentLine[] {
  if (isEmpty(v)) return [];
  if (Array.isArray(v)) return v.filter((x) => !isEmpty(x)).map(rowLine);
  if (isObject(v)) {
    return Object.entries(v).filter(([, x]) => !isEmpty(x)).map(([k, x]) => ({ lead: wordKey(k), text: inline(x) }));
  }
  return [{ lead: null, text: humanName(String(v)) }];
}

/** The sections of the detail: one for each key of the answer, in the order of the answer. */
export function sectionsOf(consent: Record<string, unknown>): ConsentSection[] {
  return Object.entries(consent).map(([key, value]) => {
    // The rules and layout stay as on the panel of before: a count for each part, and the whole
    // text in the fold. A timer rule ("runs with no member"), a lookup and a rollup stay visible.
    // The member approves the hash of every term, so the dialog never shows less than the app gets.
    if (key === "shapes") {
      const [raw] = rawSectionsOf({ [key]: value });
      return { ...raw, label: labelOf(key) };
    }
    return { key, label: labelOf(key), lines: linesOf(value) };
  });
}

// ── The plain summary ──────────────────────────────────────────────────────

export type PlainKey = "does" | "reads" | "changes" | "sees" | "sends" | "runs";

export interface PlainRow {
  key: PlainKey;
  label: string;
  lines: string[];
}

export const PLAIN_LABELS: Record<string, string> = {
  does: "What it does",
  reads: "What it reads",
  changes: "What it changes",
  sees: "Who sees it",
  sends: "What it sends",
  runs: "Where it runs",
};
export const RUNS_LINE = "In each person's browser, with their own access.";
/** A connection with `as: org` uses one shared account, so a run does not use the access of each person. */
export const sharedRunLine = (names: string[]): string =>
  `Uses one shared account, not the access of each person, for: ${names.join(", ")}.`;
export const NOTHING_LINE = "Nothing.";

const list = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string" && !!x) : []);
const objectsOf = (v: unknown): string[] => (Array.isArray(v)
  ? v.flatMap((r) => (isObject(r) && typeof r.object === "string" ? [r.object] : [])) : []);

const names = (v: unknown): string => list(v).map(humanName).join(", ");

/** What a core read of another app reads, in words (BRAIN-8a). The twin is `_CORE_READ_WORDS` in `studio_tools.py`. */
export const CORE_READ_WORDS: Readonly<Record<string, string>> = {
  "crm.list_leads": "CRM leads", "crm.get_lead": "CRM leads",
  "crm.list_deals": "CRM deals", "crm.get_deal": "CRM deals",
  "crm.list_contacts": "CRM contacts", "crm.get_contact": "CRM contacts",
  "crm.list_organizations": "CRM companies", "crm.get_organization": "CRM companies",
  "projects.list_tasks": "project tasks", "projects.get_task": "project tasks",
};

/** The words of the core reads, each once, and the other door ops. */
function coreReads(ops: string[]): { reads: string[]; others: string[] } {
  const known = (o: string) => Object.hasOwn(CORE_READ_WORDS, o);
  return {
    reads: [...new Set(ops.filter(known).map((o) => CORE_READ_WORDS[o]))],
    others: ops.filter((o) => !known(o)),
  };
}

/** The label of each object by name, for the plain summary. An object with no label has no entry. */
export function objectLabels(objects: ReadonlyArray<{ name: string; label: string | null }>): Record<string, string> {
  return Object.fromEntries(objects.flatMap((o) => (o.label?.trim() ? [[o.name, o.label.trim()]] : [])));
}

/** "a", "a and b", "a, b and c". */
const joinAnd = (items: string[]): string => (items.length < 2
  ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`);

/** The plural of the last word: "reply" gives "replies", "box" gives "boxes", "ticket" gives "tickets". */
export function pluralOf(phrase: string): string {
  if (/[^aeiou]y$/i.test(phrase)) return `${phrase.slice(0, -1)}ies`;
  if (/(s|x|z|ch|sh)$/i.test(phrase)) return `${phrase}es`;
  return `${phrase}s`;
}

/** How each operation reads in a sentence about what the app does. */
const OP_VERBS: Record<string, string> = {
  list: "looks through",
  get: "opens",
  create: "adds",
  update: "edits",
  delete: "removes",
  aggregate: "counts",
  tree: "looks through",
  history: "reads the history of",
  render: "makes documents from",
  runs: "reads the runs of",
};

/** The display name of a connection: "gmail" reads "Gmail". The same table as `providerLabel`. */
export const connectionName = (name: string): string => providerLabel(name);

/**
 * The six rows of the install dialog, in plain words. It walks the same answer as `sectionsOf`, so a
 * part that this summary does not name still shows in the detail. The Python twin is `_plain_rows` in
 * `acb_skills/studio_tools.py`. Both fences read the one case in `tests/fixtures/install_words_cases.json`. `purpose` is the line
 * that the app states for itself, and `labels` holds the label of each object. A page that has neither
 * gets a line from the names of the records.
 */
export function plainSummaryOf(
  consent: Record<string, unknown>, purpose?: string | null, labels: Record<string, string> = {},
): PlainRow[] {
  const get = (k: string): Record<string, unknown> => (isObject(consent[k]) ? (consent[k] as Record<string, unknown>) : {});
  const reads = objectsOf(consent.reads);
  const writes = objectsOf(consent.writes);
  const all = [...new Set([...reads, ...writes])];
  /** "Ticket replies" for a list. The label of the object wins, and else its name in words. */
  const plural = (name: string): string => sentenceCase(pluralOf(labels[name] ?? humanName(name)));
  /** "replies" in a sentence: an object named after another ("ticket_reply" after "ticket") drops that name. */
  const noun = (name: string): string => {
    if (labels[name]) return pluralOf(labels[name]).toLowerCase();
    const parent = all.find((o) => o !== name && name.startsWith(`${o}_`));
    return pluralOf(humanName(parent ? name.slice(parent.length + 1) : name)).toLowerCase();
  };
  const plurals = (v: unknown): string => joinAnd(list(v).map(plural));

  const does: string[] = [];
  if (purpose?.trim()) does.push(purpose.trim());
  else if (all.length > 0) does.push(`Keeps your ${joinAnd(all.map(noun))}.`);
  const odd = Object.entries(get("unclassified")).filter(([, x]) => !isEmpty(x)).map(([k]) => humanName(k));
  if (odd.length > 0) does.push(`Has parts that this screen cannot describe: ${odd.join(", ")}.`);
  if (does.length === 0) does.push("This app holds no records of its own.");

  const readLines: string[] = [];
  if (reads.length > 0) readLines.push(`${joinAnd(reads.map(plural))}.`);
  const links = names(consent.links);
  if (links) readLines.push(`Records of other apps: ${links}.`);
  const knowledge = names(consent.knowledge);
  if (knowledge) readLines.push(`Knowledge: ${knowledge}.`);

  const changeLines = (Array.isArray(consent.writes) ? consent.writes : []).flatMap((r) => {
    if (!isObject(r) || typeof r.object !== "string") return [];
    const verbs = [...new Set(list(r.ops).map((o) => OP_VERBS[o] ?? humanName(o)))];
    return [`${sentenceCase(joinAnd(verbs.length > 0 ? verbs : ["changes"]))} ${noun(r.object)}.`];
  });
  const hooks = get("hooks");
  if (!isEmpty(hooks)) changeLines.push("Adds parts to the shell or to other apps.");

  const viewers = get("viewers");
  const seesLines: string[] = [];
  const open = plurals(viewers.open);
  const restricted = plurals(viewers.restricted);
  if (open) seesLines.push(`Everyone who opens the app sees: ${open}.`);
  if (restricted) seesLines.push(`Only some roles see: ${restricted}.`);
  if (seesLines.length === 0) seesLines.push("Everyone who opens the app.");
  const sensitive = (Array.isArray(consent.sensitive_fields) ? consent.sensitive_fields : []).flatMap((r) =>
    (isObject(r) && typeof r.object === "string" && typeof r.field === "string"
      ? [`${humanName(r.field)} in ${noun(r.object)}`] : []));
  if (sensitive.length > 0) seesLines.push(`Marked private: ${sensitive.join(", ")}.`);

  const sends = get("sends");
  const sendLines: string[] = [];
  const through = list(sends.integrations).map(connectionName).join(", ");
  if (through) sendLines.push(`Sends through: ${through}.`);
  const tools = names(sends.mcp_tools);
  if (tools) sendLines.push(`Calls tools of other services: ${tools}.`);
  const flows = names(sends.workflows);
  if (flows) sendLines.push(`Starts workflows: ${flows}.`);
  if (list(sends.app_workflows).length > 0) sendLines.push("Runs workflows of its own.");
  const logic = names(sends.logic);
  if (logic) sendLines.push(`Runs logic: ${logic}.`);
  const core = coreReads(list(sends.door_ops));
  if (core.reads.length > 0) sendLines.push(`Reads with the access of the person who uses it: ${core.reads.join(", ")}.`);
  const doors = names(core.others);
  if (doors) sendLines.push(`Uses actions of other apps: ${doors}.`);
  const unknown = names(sends.unknown);
  if (unknown) sendLines.push(`Uses actions that this screen cannot describe: ${unknown}.`);
  const connections = get("connections");
  const sent = new Set(list(sends.integrations));
  const connected = [...list(connections.providers), ...list(connections.mcp_servers)].filter((c) => !sent.has(c));
  if (connected.length > 0) sendLines.push(`Connects to: ${connected.map(connectionName).join(", ")}.`);
  const needs = Array.isArray(connections.needs) ? connections.needs.filter(isObject) : [];
  const shared = needs.filter((n) => n.as === "org" && typeof n.name === "string").map((n) => connectionName(n.name as string));
  if (shared.length > 0) sendLines.push(`Uses one shared account for: ${shared.join(", ")}.`);
  const unreadable = names(connections.unknown);
  if (unreadable) sendLines.push(`Has connection items that this screen cannot describe: ${unreadable}.`);

  const runtime = get("runtime");
  const kind = typeof runtime.kind === "string" ? runtime.kind : "none";
  const runLines: string[] = [];
  const named = typeof consent.run_as === "string" && consent.run_as ? consent.run_as : null;
  runLines.push(named || shared.length > 0 ? "In each person's browser." : RUNS_LINE);
  if (named) runLines.push(`A run uses the access of ${named}, not of the person who starts it.`);
  if (shared.length > 0) runLines.push(sharedRunLine(shared));
  if (kind !== "none") runLines.push(`Part of it runs as ${humanName(kind)} code on a server.`);

  const row = (key: PlainKey, lines: string[], empty = NOTHING_LINE): PlainRow =>
    ({ key, label: PLAIN_LABELS[key], lines: lines.length > 0 ? lines : [empty] });
  return [
    row("does", does), row("reads", readLines), row("changes", changeLines, "Nothing. It does not change records."),
    row("sees", seesLines), row("sends", sendLines, "Nothing leaves this app."), row("runs", runLines),
  ];
}

/** The title of the dialog for a scope: `org` or `group:<slug>`. */
export function scopeTitle(scope: string): string {
  return scope === "org" ? "Install for the team" : `Install for the group ${scope.replace(/^group:/, "")}`;
}

/** The words of the button in the app bar. It opens the dialog, and the dialog holds the action. */
export function triggerLabel(a: ConsentAnswer, scope: string): string {
  const action = actionOf(a);
  if (action.kind === "done") return "Installed ✓";
  if (action.kind === "install") return scopeTitle(scope);
  return action.kind === "approve" ? "Review the update" : "Update for the team";
}
