/**
 * The install consent of an app (`ai_studio.md` §14 J6, slice J6b-2, task 1426).
 *
 * `GET /api/studio/packages/<id>/install/consent?scope=` answers what an install at a scope asks
 * the installer to agree to. `POST /api/studio/packages/<id>/install` installs, and it carries the
 * `consent_hash` of the answer that the installer read. A 409 `consent_changed` means that the
 * live version asks for more than the answer showed, so the flow reads the consent again.
 *
 * STU-CF-1a: the POST also carries the `version` and the `files_sha256` of that answer. Where the
 * organization lets the owner approve their own version, the gateway approves it with them, and
 * the org install goes on with no second approver.
 *
 * This module holds NO list of capabilities. `sectionsOf` walks the answer, and a new key in the
 * answer draws as a new section with no change here. `LABELS` only gives a heading to a key that
 * it knows, and every other key gets its own name as its heading.
 *
 * Pure of React. Fence: `installConsent.test.ts` and `InstallConsent.test.tsx`.
 */

/** The consent route answer, as the gateway sends it. */
export interface ConsentAnswer {
  scope_kind: string;
  scope: string;
  version: number;
  installed_version: number | null;
  /** What the app asks. Its keys are the rows of the screen. */
  consent: Record<string, unknown>;
  consent_hash: string;
  /** What the live version adds to the installed one. Null when the scope holds no install. */
  widens: string[] | null;
  /** The hash of the files of the live version (STU-CF-1a). Null for no files, or an older gateway. */
  files_sha256: string | null;
}

export type ConsentRead =
  | { kind: "ok"; answer: ConsentAnswer }
  /** The member may not install, the switch is off, or the app has no live version. Draw nothing. */
  | { kind: "hidden" }
  | { kind: "error"; message: string };

export type InstallResult =
  | { kind: "installed"; created: boolean; version: number | null }
  /** 202: the org install waits for a review. Nothing is installed. */
  | { kind: "pending" }
  /**
   * 409 `consent_changed`: the consent moved after the read. 409 `version_changed` (STU-CF-1a):
   * a new version went live after the read. In both, the flow reads the terms again.
   */
  | { kind: "changed"; message: string }
  | { kind: "error"; status: number; message: string };

export const READ_FAILED_LINE = "The install terms did not load. Try again.";
export const INSTALL_FAILED_LINE = "The install did not work. Try again.";
export const OFFLINE_LINE = "The request did not go through. Check your connection and try again.";
export const CHANGED_LINE = "The app changed after you read it. Read the terms again, then install.";
export const GONE_LINE = "This app is no longer available to install.";
export const PENDING_LINE = "Sent for review. The app installs for your organization after a reviewer approves it.";

import { providerLabel } from "@/app/integrations/lib/providerLabel";

const isObject = (v: unknown): v is Record<string, unknown> =>
  !!v && typeof v === "object" && !Array.isArray(v);
const text = (v: unknown): string | null => (typeof v === "string" && v ? v : null);

/** The consent answer of the wire, or null when the body is not one. */
export function parseConsent(body: unknown): ConsentAnswer | null {
  if (!isObject(body) || !isObject(body.consent)) return null;
  const hash = text(body.consent_hash);
  if (!hash || typeof body.version !== "number") return null;
  const widens = Array.isArray(body.widens) ? body.widens.filter((l): l is string => typeof l === "string")
    : body.widens === null || body.widens === undefined ? null : undefined;
  if (widens === undefined) return null;
  return {
    scope_kind: text(body.scope_kind) ?? "",
    scope: text(body.scope) ?? "",
    version: body.version,
    installed_version: typeof body.installed_version === "number" ? body.installed_version : null,
    consent: body.consent,
    consent_hash: hash,
    widens,
    files_sha256: typeof body.files_sha256 === "string" && /^[0-9a-f]{64}$/.test(body.files_sha256)
      ? body.files_sha256 : null,
  };
}

/** The sentence of a gateway refusal: `{detail: {code, message}}`, `{detail: "sentence"}` or `{message}`. */
function sentenceOf(body: unknown): string | null {
  const detail = isObject(body) ? body.detail : undefined;
  return (isObject(detail) ? text(detail.message) : null)
    ?? (typeof detail === "string" ? text(detail) : null)
    ?? (isObject(body) ? text(body.message) : null);
}

const codeOf = (body: unknown): string | null =>
  isObject(body) && isObject(body.detail) ? text(body.detail.code) : null;

const consentUrl = (pkg: string, scope: string): string =>
  `/api/studio/packages/${encodeURIComponent(pkg)}/install/consent?scope=${encodeURIComponent(scope)}`;

/**
 * Read the consent at a scope. A 403, a 404 and a 409 (no live version) draw no screen: the member
 * may not install, or there is nothing to install. Any other failure is an error line.
 */
export async function getConsent(pkg: string, scope: string, fetchImpl: typeof fetch = fetch): Promise<ConsentRead> {
  try {
    const res = await fetchImpl(consentUrl(pkg, scope));
    if (res.status === 403 || res.status === 404 || res.status === 409) return { kind: "hidden" };
    const body = await res.json().catch(() => null);
    if (!res.ok) return { kind: "error", message: sentenceOf(body) ?? READ_FAILED_LINE };
    const answer = parseConsent(body);
    return answer ? { kind: "ok", answer } : { kind: "error", message: READ_FAILED_LINE };
  } catch {
    return { kind: "error", message: OFFLINE_LINE };
  }
}

/**
 * The 409 codes that mean "the answer on screen is old". The install always sends the `version`
 * of the read (STU-CF-1a), so a publish while the screen is open gives `version_changed`. Each
 * code makes the flow read the terms again, so the next press installs what the screen shows.
 */
const RE_READ_CODES = new Set(["consent_changed", "version_changed"]);

/** What the install sends back from the answer that the installer read. */
export type InstallRead = Pick<ConsentAnswer, "consent_hash" | "version" | "files_sha256">;

/** The body of the POST: the scope, and the hash, the version and the files hash of the read. */
export function installBody(scope: string, read: InstallRead): Record<string, unknown> {
  const body: Record<string, unknown> = { scope, consent_hash: read.consent_hash, version: read.version };
  if (read.files_sha256) body.files_sha256 = read.files_sha256;
  return body;
}

/** Install at the scope, with what the installer read (`installBody`). */
export async function installPackage(
  pkg: string, scope: string, read: InstallRead, fetchImpl: typeof fetch = fetch,
): Promise<InstallResult> {
  try {
    const res = await fetchImpl(`/api/studio/packages/${encodeURIComponent(pkg)}/install`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(installBody(scope, read)),
    });
    const body = await res.json().catch(() => null);
    if (res.status === 202) return { kind: "pending" };
    if (res.ok) {
      const install = isObject(body) && isObject(body.install) ? body.install : null;
      return {
        kind: "installed",
        created: isObject(body) ? body.created !== false : true,
        version: install && typeof install.version === "number" ? install.version : null,
      };
    }
    if (res.status === 409 && RE_READ_CODES.has(codeOf(body) ?? "")) {
      return { kind: "changed", message: sentenceOf(body) ?? CHANGED_LINE };
    }
    return { kind: "error", status: res.status, message: sentenceOf(body) ?? INSTALL_FAILED_LINE };
  } catch {
    return { kind: "error", status: 0, message: OFFLINE_LINE };
  }
}

// ── What the screen draws ──────────────────────────────────────────────────

/** One line of a section. `lead` is the name of the thing, and `text` is the rest. */
export interface ConsentLine {
  lead: string | null;
  text: string;
}

export interface ConsentSection {
  /** The key of the answer. */
  key: string;
  label: string;
  lines: ConsentLine[];
}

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
export const EMPTY_LINE = "None";

/** The one line of the rules and layout. The hash of the terms binds the exact text, and the server checks it. */
export const SHAPES_LINE = "The exact rules, fields and layout are part of what you approve.";

/** "sensitive_fields" gives "Sensitive fields". */
export function humanKey(key: string): string {
  const words = key.replace(/[_-]+/g, " ").trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : key;
}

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
    // The exact rules and layout are raw JSON. They bind through the hash, and one line says so.
    if (key === "shapes") {
      return { key, label: labelOf(key), lines: isEmpty(value) ? [] : [{ lead: null, text: SHAPES_LINE }] };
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
export const NOTHING_LINE = "Nothing.";

const list = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string" && !!x) : []);
const objectsOf = (v: unknown): string[] => (Array.isArray(v)
  ? v.flatMap((r) => (isObject(r) && typeof r.object === "string" ? [r.object] : [])) : []);

const names = (v: unknown): string => list(v).map(humanName).join(", ");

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
 * `acb_skills/studio_tools.py`, and both read the same case in their fences. `purpose` is the line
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
  const doors = names(sends.door_ops);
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
  runLines.push(named ? "In each person's browser." : RUNS_LINE);
  if (named) runLines.push(`A run uses the access of ${named}, not of the person who starts it.`);
  if (kind !== "none") runLines.push(`Part of it runs as ${humanName(kind)} code on a server.`);

  const row = (key: PlainKey, lines: string[], empty = NOTHING_LINE): PlainRow =>
    ({ key, label: PLAIN_LABELS[key], lines: lines.length > 0 ? lines : [empty] });
  return [
    row("does", does), row("reads", readLines), row("changes", changeLines, "Nothing. It does not change records."),
    row("sees", seesLines), row("sends", sendLines, "Nothing leaves this app."), row("runs", runLines),
  ];
}

export type InstallAction =
  | { kind: "install" | "update" | "approve"; label: string }
  /** The scope holds this version, so nothing is left to do. */
  | { kind: "done"; label: string };

/** The button of the answer. A move that widens is an Approve, a first install is an Install. */
export function actionOf(a: ConsentAnswer): InstallAction {
  if (a.installed_version === null) return { kind: "install", label: "Install" };
  if (a.installed_version === a.version) return { kind: "done", label: `Installed at version ${a.version}` };
  if (a.widens && a.widens.length > 0) return { kind: "approve", label: "Approve and update" };
  return { kind: "update", label: "Update" };
}

/** The title of the screen for a scope: `org` or `group:<slug>`. */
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

// ── The flow ───────────────────────────────────────────────────────────────

export interface InstallView {
  phase: "loading" | "ready" | "hidden" | "gone" | "error";
  answer: ConsentAnswer | null;
  busy: boolean;
  /** A 409 moved the consent. The screen shows the new answer and a short note. */
  changed: boolean;
  problem: string | null;
  result: { kind: "installed"; version: number | null } | { kind: "pending" } | null;
}

export const INITIAL_VIEW: InstallView = {
  phase: "loading", answer: null, busy: false, changed: false, problem: null, result: null,
};

export interface InstallFlow {
  load: () => Promise<void>;
  install: () => Promise<void>;
  /** The page left. No call sets a state after this. */
  dispose: () => void;
  view: () => InstallView;
}

/**
 * The flow of one screen. `install` sends the hash, the version and the files hash of the answer
 * that the screen shows. On a 409 `consent_changed` or `version_changed` it reads the consent
 * again, shows the new answer with `changed` set, and sends nothing more. The installer then reads
 * the new terms and presses the button again.
 */
export function createInstallFlow(
  pkg: string, scope: string,
  opts: { onChange: (v: InstallView) => void; fetchImpl?: typeof fetch },
): InstallFlow {
  const fetchImpl = opts.fetchImpl ?? ((...a: Parameters<typeof fetch>) => fetch(...a));
  let view: InstallView = INITIAL_VIEW;
  let alive = true;
  const set = (patch: Partial<InstallView>) => {
    if (!alive) return;
    view = { ...view, ...patch };
    opts.onChange(view);
  };
  const apply = (read: ConsentRead, extra: Partial<InstallView> = {}) => {
    if (read.kind === "ok") set({ phase: "ready", answer: read.answer, ...extra });
    else if (read.kind === "hidden") set({ phase: "hidden", answer: null, ...extra });
    else if (view.answer) set({ problem: read.message, ...extra });
    else set({ phase: "error", problem: read.message, ...extra });
  };
  return {
    view: () => view,
    dispose: () => { alive = false; },
    async load() {
      const read = await getConsent(pkg, scope, fetchImpl);
      apply(read);
    },
    async install() {
      const shown = view.answer;
      if (!shown || view.busy || view.result?.kind === "pending" || actionOf(shown).kind === "done") return;
      set({ busy: true, problem: null, changed: false, result: null });
      const out = await installPackage(pkg, scope, shown, fetchImpl);
      if (out.kind === "changed") {
        const read = await getConsent(pkg, scope, fetchImpl);
        if (read.kind === "hidden") {
          // The app left while the member read. Keep the card and say why.
          set({ phase: "gone", busy: false, changed: false, problem: null });
        } else {
          apply(read, { busy: false, changed: read.kind === "ok" });
          if (read.kind !== "ok") set({ problem: out.message });
        }
      } else if (out.kind === "error") {
        set({ busy: false, problem: out.message });
      } else if (out.kind === "pending") {
        set({ busy: false, result: { kind: "pending" } });
      } else {
        // The scope holds a new version, so read the answer of now. A failed read keeps the old one.
        const read = await getConsent(pkg, scope, fetchImpl);
        apply(read, { busy: false, result: { kind: "installed", version: out.version } });
      }
    },
  };
}

// ── The consent of the named member (STU-B6c-3, task 5025, D248.3) ───────────
//
// Another person can name a member as `run_as` of an install (B6c-2). That member must consent
// before a run uses their name. One read answers "which installs name me": the same read feeds the
// Studio needs item (`routes/shell/needs.py`) and the line on the J6 screen. The gateway serves it
// (STU-B6c-3b, `packages.list_run_as_consent`), behind STUDIO_RUN_AS_CONSENT_ORGS.
//
//   GET /api/studio/run-as/consent  ->  { items: [{ package_id, scope, run_as, set_by, consented, declined }] }
//
// `run_as` is the session member. `set_by` is the address of the person who named them.
// Consent and withdraw are the B6c-2 routes: `POST` and `DELETE`
// `/api/studio/packages/<id>/install/run-as/consent` with the body `{scope}`. The DELETE is also
// the decline of a member who never consented. It stamps `declined`, so the needs item goes.
// Fence: `installConsent.test.ts` and `InstallConsent.test.tsx`.

/** One install that names the session member. */
export interface RunAsWait {
  package_id: string;
  scope: string;
  run_as: string;
  set_by: string | null;
  consented: boolean;
  /** The member withdrew or declined (STU-B6c-3b). An older gateway leaves it out: false. */
  declined: boolean;
}

export const RUN_AS_FAILED_LINE = "The consent did not save. Try again.";
export const RUN_AS_READ_FAILED_LINE = "Your consent for this app did not load. Try again.";
export const RUN_AS_CONSENTED_LINE = "You consented. A run of this app can use your name.";
export const RUN_AS_WITHDRAWN_LINE = "You withdrew your consent. A run of this app cannot use your name.";
export const RUN_AS_DECLINED_LINE = "You declined. A run of this app cannot use your name.";

/** The flag of the slice. It is off unless the build sets it to 1. */
export const runAsConsentOn = (value: string | undefined): boolean => value === "1";

/** Read the install list of the answer. A row that is not whole is left out. */
export function parseRunAsWaits(body: unknown): RunAsWait[] {
  const items = isObject(body) && Array.isArray(body.items) ? body.items : [];
  const out: RunAsWait[] = [];
  for (const row of items) {
    if (!isObject(row)) continue;
    const pkg = text(row.package_id);
    const scope = text(row.scope);
    const runAs = text(row.run_as);
    if (!pkg || !scope || !runAs) continue;
    out.push({
      package_id: pkg, scope, run_as: runAs, set_by: text(row.set_by),
      consented: row.consented === true, declined: row.declined === true,
    });
  }
  return out;
}

/** The members named by another person. A member who named self has no item. */
export const namedByOther = (w: RunAsWait): boolean => w.set_by !== null && w.set_by !== w.run_as;

/** The items of the needs list: named by another person, with no consent and no refusal. */
export const pendingWaits = (waits: RunAsWait[]): RunAsWait[] =>
  waits.filter((w) => namedByOther(w) && !w.consented && !w.declined);

/** The wait that holds this install, or null. */
export const waitAt = (waits: RunAsWait[], pkg: string, scope: string): RunAsWait | null =>
  waits.find((w) => w.package_id === pkg && w.scope === scope) ?? null;

/**
 * The short name of who set the `run_as`: the local part of an address, and an agent's name. It
 * matches `_who` of `routes/shell/needs.py`, so the needs row and the line say the same word
 * (STU-B6c-3c). One gap: an `mcp:<slug>` stamp shows raw here and as the client name there. A
 * `run_as` is set by a member, so no such stamp reaches this line today.
 */
export function setterLabel(setBy: string | null): string {
  const raw = (setBy ?? "").trim();
  if (!raw) return "Somebody";
  if (raw.startsWith("agent:")) return raw.slice("agent:".length) || raw;
  const at = raw.indexOf("@");
  return at > 0 ? raw.slice(0, at) : raw;
}

/** The one line of the J6 screen. It names who set the `run_as`. */
export function runAsLine(w: RunAsWait): string {
  return `${setterLabel(w.set_by)} named you to run this app as you.`;
}

export type RunAsRead = { ok: true; waits: RunAsWait[] } | { ok: false; message: string };

/**
 * The read of the named member. A 401, 403 or 404 is a switch that is off or a member with no
 * access, so it reads as no install. Each other failure is an error that the line says (review R4).
 */
export async function readRunAsWaits(fetchImpl: typeof fetch = fetch, pkg?: string): Promise<RunAsRead> {
  try {
    // The page asks for its own app, so an install past the newest 50 still shows (STU-B6c-3c).
    const query = pkg ? `?package=${encodeURIComponent(pkg)}` : "";
    const res = await fetchImpl(`/api/studio/run-as/consent${query}`);
    if (res.status === 401 || res.status === 403 || res.status === 404) return { ok: true, waits: [] };
    if (!res.ok) return { ok: false, message: RUN_AS_READ_FAILED_LINE };
    return { ok: true, waits: parseRunAsWaits(await res.json().catch(() => null)) };
  } catch {
    return { ok: false, message: OFFLINE_LINE };
  }
}

/** The waits only, with an error read as none. */
export async function getRunAsWaits(fetchImpl: typeof fetch = fetch): Promise<RunAsWait[]> {
  const read = await readRunAsWaits(fetchImpl);
  return read.ok ? read.waits : [];
}

export type RunAsWrite = { ok: true } | { ok: false; message: string };

/** Record (`consent` true) or withdraw (`consent` false) the consent of the session member. */
export async function writeRunAsConsent(
  pkg: string, scope: string, consent: boolean, fetchImpl: typeof fetch = fetch,
): Promise<RunAsWrite> {
  try {
    const res = await fetchImpl(`/api/studio/packages/${encodeURIComponent(pkg)}/install/run-as/consent`, {
      method: consent ? "POST" : "DELETE",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ scope }),
    });
    if (res.ok) return { ok: true };
    const body = await res.json().catch(() => null);
    return { ok: false, message: sentenceOf(body) ?? RUN_AS_FAILED_LINE };
  } catch {
    return { ok: false, message: OFFLINE_LINE };
  }
}

export interface RunAsView {
  /** `error`: the read failed. `problem` holds the sentence, and the line offers Retry. */
  phase: "loading" | "hidden" | "ready" | "error";
  wait: RunAsWait | null;
  busy: boolean;
  problem: string | null;
  /**
   * What the last write did, or the state that the page loaded in. The item leaves the needs list
   * after each one. A load of a consented install reads `consented`, and a declined one `declined`.
   */
  done: "consented" | "withdrawn" | "declined" | null;
}

export const INITIAL_RUN_AS_VIEW: RunAsView = { phase: "loading", wait: null, busy: false, problem: null, done: null };

export interface RunAsFlow {
  /** The read. Retry calls it again. */
  load: () => Promise<void>;
  consent: () => Promise<void>;
  /** The DELETE. After a consent it is a withdraw, and before one it is a decline. */
  withdraw: () => Promise<void>;
  dispose: () => void;
  view: () => RunAsView;
}

/**
 * The flow of the consent line. `load` shows the line only when another person named the member.
 * A member who named self gets `hidden`. A write that succeeds sets `done` and flips `consented`.
 * `onDone` lets the page tell the shell to read the needs list again.
 */
export function createRunAsFlow(
  pkg: string, scope: string,
  opts: { onChange: (v: RunAsView) => void; onDone?: () => void; fetchImpl?: typeof fetch },
): RunAsFlow {
  const fetchImpl = opts.fetchImpl ?? ((...a: Parameters<typeof fetch>) => fetch(...a));
  let view = INITIAL_RUN_AS_VIEW;
  let alive = true;
  const set = (patch: Partial<RunAsView>) => {
    if (!alive) return;
    view = { ...view, ...patch };
    opts.onChange(view);
  };
  const write = async (consent: boolean) => {
    const w = view.wait;
    if (!w || view.busy) return;
    set({ busy: true, problem: null });
    const out = await writeRunAsConsent(pkg, scope, consent, fetchImpl);
    if (!out.ok) { set({ busy: false, problem: out.message }); return; }
    const done = consent ? "consented" : w.consented ? "withdrawn" : "declined";
    set({ busy: false, wait: { ...w, consented: consent, declined: !consent }, done });
    opts.onDone?.();
  };
  return {
    view: () => view,
    dispose: () => { alive = false; },
    async load() {
      if (view.phase === "error") set({ phase: "loading", problem: null });
      const read = await readRunAsWaits(fetchImpl, pkg);
      if (!read.ok) { set({ phase: "error", wait: null, problem: read.message }); return; }
      const w = waitAt(read.waits, pkg, scope);
      if (!w || !namedByOther(w)) set({ phase: "hidden", wait: null });
      // A page that loads after an answer says the answer (review P3).
      else set({ phase: "ready", wait: w, done: w.consented ? "consented" : w.declined ? "declined" : null });
    },
    consent: () => write(true),
    withdraw: () => write(false),
  };
}
