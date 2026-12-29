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
import { copyBlockedLines } from "./copyBlocked";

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
  /** BRAIN-9e. Why other apps cannot keep a copy yet, in words. No part of what the installer agrees to. */
  copy_blocked: string[];
  /** The hash of the files of the live version (STU-CF-1a). Null for no files, or an older gateway. */
  files_sha256: string | null;
}

export type ConsentRead =
  | { kind: "ok"; answer: ConsentAnswer }
  /** The member may not install, the switch is off, or the app has no live version. Draw nothing. */
  | { kind: "hidden"; why: Refusal }
  | { kind: "error"; message: string };

/** A refusal of the gateway, for a screen that says what helps (SHARE-3a-2b). `message` is the sentence of the server. */
export interface Refusal {
  status: number;
  code: string | null;
  message: string | null;
  /** A version that waits for an approval, and the state of its review. */
  version: number | null;
  review: string | null;
}

export type InstallResult =
  | { kind: "installed"; created: boolean; version: number | null }
  /** 202: the org install waits for a review. Nothing is installed. */
  | { kind: "pending" }
  /**
   * 409 `consent_changed`: the consent moved after the read. 409 `version_changed` (STU-CF-1a):
   * a new version went live after the read. In both, the flow reads the terms again.
   */
  | { kind: "changed"; message: string }
  | { kind: "error"; status: number; message: string; why?: Refusal };

export const READ_FAILED_LINE = "The install terms did not load. Try again.";
export const INSTALL_FAILED_LINE = "The install did not work. Try again.";
export const OFFLINE_LINE = "The request did not go through. Check your connection and try again.";
export const CHANGED_LINE = "The app changed after you read it. Read the terms again, then install.";
export const GONE_LINE = "This app is no longer available to install.";
export const PENDING_LINE = "Sent for review. The app installs for your organization after a reviewer approves it.";

const isObject = (v: unknown): v is Record<string, unknown> =>
  !!v && typeof v === "object" && !Array.isArray(v);
const text = (v: unknown): string | null => (typeof v === "string" && v ? v : null);

/** BRAIN-9a. The words of an app that the member cannot open. */
export const OTHER_APP = "another app";

/**
 * BRAIN-9a. The consent and the `widens` lines with the UUID of each other app replaced by its owner
 * and its name, or by "another app" when the answer has no name for it. The author of that app chooses
 * the name, so the owner stands before it (task 6835). The gateway takes each quote and each bracket out of
 * the name (`app_exports.app_names`). The Python twin is `_named_apps` in `acb_skills/studio_tools.py`.
 */
export function namedApps(
  consent: Record<string, unknown>, widens: string[] | null, apps: unknown,
): { consent: Record<string, unknown>; widens: string[] | null } {
  if (!Array.isArray(consent.app_reads)) return { consent, widens };
  const names = isObject(apps) ? apps : {};
  const shown = (app: unknown): string => {
    const found = typeof app === "string" && Object.hasOwn(names, app) ? names[app] : null;
    const name = isObject(found) ? text(found.name) : null;
    const owner = isObject(found) ? text(found.owner) : null;
    return name && owner ? `${owner}'s app "${name.replaceAll('"', "")}"` : OTHER_APP;
  };
  let lines = widens;
  for (const r of consent.app_reads) {
    const app = isObject(r) ? text(r.app) : null;
    if (app && lines) lines = lines.map((l) => l.split(`the app \`${app}\``).join(shown(app)));
  }
  const app_reads = consent.app_reads.map((r) => (isObject(r) ? { ...r, app: shown(r.app) } : r));
  return { consent: { ...consent, app_reads }, widens: lines };
}

/** The consent answer of the wire, or null when the body is not one. */
export function parseConsent(body: unknown): ConsentAnswer | null {
  if (!isObject(body) || !isObject(body.consent)) return null;
  const hash = text(body.consent_hash);
  if (!hash || typeof body.version !== "number") return null;
  const widens = Array.isArray(body.widens) ? body.widens.filter((l): l is string => typeof l === "string")
    : body.widens === null || body.widens === undefined ? null : undefined;
  if (widens === undefined) return null;
  const named = namedApps(body.consent, widens, body.apps);
  return {
    scope_kind: text(body.scope_kind) ?? "",
    scope: text(body.scope) ?? "",
    version: body.version,
    installed_version: typeof body.installed_version === "number" ? body.installed_version : null,
    consent: named.consent,
    consent_hash: hash,
    widens: named.widens,
    copy_blocked: copyBlockedLines(body.copy_blocked),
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

function refusalOf(status: number, body: unknown): Refusal {
  const detail = isObject(body) && isObject(body.detail) ? body.detail : {};
  return {
    status, code: codeOf(body), message: sentenceOf(body),
    version: typeof detail.version === "number" ? detail.version : null, review: text(detail.review_status),
  };
}

const consentUrl = (pkg: string, scope: string): string =>
  `/api/studio/packages/${encodeURIComponent(pkg)}/install/consent?scope=${encodeURIComponent(scope)}`;

/**
 * Read the consent at a scope. A 403, a 404 and a 409 (no live version) draw no screen: the member
 * may not install, or there is nothing to install. Any other failure is an error line.
 */
export async function getConsent(pkg: string, scope: string, fetchImpl: typeof fetch = fetch): Promise<ConsentRead> {
  try {
    const res = await fetchImpl(consentUrl(pkg, scope));
    const body = await res.json().catch(() => null);
    if (res.status === 403 || res.status === 404 || res.status === 409) return { kind: "hidden", why: refusalOf(res.status, body) };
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
    return { kind: "error", status: res.status, message: sentenceOf(body) ?? INSTALL_FAILED_LINE, why: refusalOf(res.status, body) };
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
  /** The full text of the lines, for a row that shows a short summary and folds the rest. */
  detail?: string;
}

/** Headings for the keys that the gateway sends today. A key that is not here uses its own name. */
const LABELS: Record<string, string> = {
  reads: "Reads",
  writes: "Writes",
  links: "Reads from other apps",
  app_reads: "Reads from",
  exports: "Other apps can read",
  sends: "Sends",
  connections: "Connections",
  viewers: "Who sees it",
  knowledge: "Knowledge it reads",
  hooks: "Hooks",
  runtime: "Runtime",
  sensitive_fields: "Sensitive fields",
  unclassified: "Other parts",
  shapes: "Rules and shapes",
  run_as: "Runs as",
};

/** What a section says when the answer holds nothing for it. */
const EMPTY: Record<string, string> = {
  sensitive_fields: "No field of this app is marked sensitive.",
  run_as: "No member is named. A run uses the member who starts it.",
};
export const EMPTY_LINE = "None";

/** "sensitive_fields" gives "Sensitive fields". */
export function humanKey(key: string): string {
  const words = key.replace(/[_-]+/g, " ").trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : key;
}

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
      .map(([k, x]) => `${k}: ${isObject(x) ? `(${inline(x)})` : inline(x)}`).join(", ");
  }
  return String(v);
}

/** A row of a list. A row that names itself (`object` or `name`) leads with that name. */
function rowLine(row: unknown): ConsentLine {
  if (!isObject(row)) return { lead: null, text: inline(row) };
  const lead = typeof row.object === "string" ? "object" : typeof row.name === "string" ? "name" : null;
  if (!lead) return { lead: null, text: inline(row) };
  const rest = Object.fromEntries(Object.entries(row).filter(([k]) => k !== lead));
  return { lead: row[lead] as string, text: inline(rest) };
}

/** The lines of one value of the answer. An empty value gives no line. */
export function linesOf(v: unknown): ConsentLine[] {
  if (isEmpty(v)) return [];
  if (Array.isArray(v)) return v.filter((x) => !isEmpty(x)).map(rowLine);
  if (isObject(v)) {
    return Object.entries(v).filter(([, x]) => !isEmpty(x)).map(([k, x]) => ({ lead: humanKey(k), text: inline(x) }));
  }
  return [{ lead: null, text: String(v) }];
}

/** Keys whose row is a short summary with the full text folded. */
const FOLDED = new Set(["shapes"]);

/** One short line for each part of a value: a count and a name for a map or a list, the value for a scalar. */
function summaryOf(v: unknown): ConsentLine[] {
  if (!isObject(v)) return linesOf(v);
  return Object.entries(v).filter(([, x]) => !isEmpty(x)).map(([k, x]) => {
    const n = Array.isArray(x) ? x.filter((y) => !isEmpty(y)).length
      : isObject(x) ? Object.entries(x).filter(([, y]) => !isEmpty(y)).length : null;
    return { lead: null, text: `${humanKey(k)}: ${n === null ? String(x) : n}` };
  });
}

/** The sections of the screen: one for each key of the answer, in the order of the answer. */
export function sectionsOf(consent: Record<string, unknown>): ConsentSection[] {
  return Object.entries(consent).map(([key, value]) => {
    const lines = linesOf(value);
    if (!FOLDED.has(key) || lines.length === 0) return { key, label: labelOf(key), lines };
    return {
      key, label: labelOf(key), lines: summaryOf(value),
      detail: lines.map((l) => `${l.lead ? `${l.lead} ` : ""}${l.text}`).join("\n"),
    };
  });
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
  return scope === "org" ? "Install for your organization" : `Install for the group ${scope.replace(/^group:/, "")}`;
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
  load: () => Promise<ConsentRead>;
  /** The answer of the gateway, or null when the press sent nothing. */
  install: () => Promise<InstallResult | null>;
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
      return read;
    },
    async install() {
      const shown = view.answer;
      if (!shown || view.busy || view.result?.kind === "pending" || actionOf(shown).kind === "done") return null;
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
      return out;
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
