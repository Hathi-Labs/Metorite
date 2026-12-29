// ── Pair a local connector: the rules of the form (LNK-4) ──────────────────
//
// Fence: `connectorPairing.test.ts`. Spec: integrations_console.md §3.8.4,
// §3.8.8 and §3.9 (d). The gateway routes are in
// `gateway/routes/integrations_connectors.py`:
//
//     POST /integrations/connectors/pair/lookup   {user_code}
//     POST /integrations/connectors/pair/approve  {user_code, name, label?,
//         access: {mode, people, groups}, notice_version, confirm_other_domain}
//
// Pure functions only. `connectorApi.ts` sends the requests, and
// `components/ConnectorPairModal.tsx` draws the screens.

import { brand, productName, type Brand } from "@/lib/brand";

import { CONNECTOR_NOTICE_VERSION } from "./connectorNotice";
import type { Connection } from "./connections";
import type { AccessMode, RuleBody } from "./whoCanUse";

// ── The code ───────────────────────────────────────────────────────────────

/** Crockford base 32, as the server reads a code (`normalise_user_code`). */
const ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";

function squash(raw: string): string {
  return raw.split(/\s+/).join("").replaceAll("-", "").toUpperCase();
}

/** The code in its shown form `ABCD-2345`, or null for a code the server refuses. */
export function normaliseCode(raw: string): string | null {
  if (typeof raw !== "string" || raw.length > 32) return null;
  const code = squash(raw).replaceAll("O", "0").replaceAll("I", "1").replaceAll("L", "1");
  if (code.length !== 8 || [...code].some((c) => !ALPHABET.includes(c))) return null;
  return `${code.slice(0, 4)}-${code.slice(4)}`;
}

/** What the field shows while the admin types: upper case, one dash after four. */
export function formatCode(raw: string): string {
  const code = squash(raw).slice(0, 8);
  return code.length > 4 ? `${code.slice(0, 4)}-${code.slice(4)}` : code;
}

// ── The lookup ─────────────────────────────────────────────────────────────

export interface Lookup {
  kind: string;
  machine: string;
  version: string;
  domain: string;
  domain_matches: boolean;
  org_domain: string | null;
  source_addr: string | null;
  started_at: string | null;
  expires_at: string | null;
  /** Only when the answer has it. The lookup does not send it today. */
  tally_release?: string;
  /** Only when the answer has it. */
  companies?: string[];
}

const str = (v: unknown): string | null => (typeof v === "string" ? v : null);

export function parseLookup(raw: unknown): Lookup | null {
  const r = (raw ?? {}) as Record<string, unknown>;
  const machine = str(r.machine);
  const domain = str(r.domain);
  if (machine === null || domain === null || typeof r.domain_matches !== "boolean") return null;
  const out: Lookup = {
    kind: str(r.kind) ?? "",
    machine,
    version: str(r.version) ?? "",
    domain,
    domain_matches: r.domain_matches,
    org_domain: str(r.org_domain),
    source_addr: str(r.source_addr),
    started_at: str(r.started_at),
    expires_at: str(r.expires_at),
  };
  const release = str(r.tally_release);
  if (release) out.tally_release = release;
  if (Array.isArray(r.companies)) {
    const names = r.companies.filter((c): c is string => typeof c === "string" && c !== "");
    if (names.length > 0) out.companies = names;
  }
  return out;
}

// ── The refusals ───────────────────────────────────────────────────────────

export type FailureKind =
  | "off"
  | "wrong"
  | "malformed"
  | "locked"
  | "paused"
  | "busy"
  | "notice_changed"
  | "name_taken"
  | "domain_mismatch"
  | "bad_name"
  | "access_manage_needed"
  | "other";

export interface Failure {
  kind: FailureKind;
  text: string;
  /** 409 `domain_mismatch`: the domain that the program typed. */
  domain?: string;
  /** 409 `domain_mismatch`: the domain of the organization. */
  orgDomain?: string;
}

function wait(seconds: number | null): string {
  if (seconds === null || !Number.isFinite(seconds) || seconds <= 0) return "Try again later.";
  const minutes = Math.ceil(seconds / 60);
  return `Try again in ${minutes} ${minutes === 1 ? "minute" : "minutes"}.`;
}

/** The refusals that the lookup and the approve share. Null for another. */
function shared(status: number, code: string | null, retryAfter: number | null): Failure | null {
  if (status === 404) {
    return { kind: "off", text: "Connecting a computer is not on for your organization." };
  }
  if (status === 429 && code === "paused") {
    return {
      kind: "paused",
      text: `${productName()} paused this form for every organization after many wrong codes. ${wait(retryAfter)}`,
    };
  }
  if (status === 429) {
    return {
      kind: "locked",
      text: `Too many wrong codes came from your organization, so this form is locked. ${wait(retryAfter)}`,
    };
  }
  if (status === 503) {
    return { kind: "busy", text: `${productName()} is busy. Try again in a minute.` };
  }
  if (status === 422 && code === "wrong_code") {
    return {
      kind: "wrong",
      text: `Check the code. It is wrong, used or expired. Ask for a new code in the ${programName()} on that computer. If the ${programName()} shows an address, check that it is the address of ${productName()}.`,
    };
  }
  if (status === 422 && code === "malformed_code") {
    return { kind: "malformed", text: "The code has 8 letters and digits, like ABCD-2345." };
  }
  return null;
}

export function lookupFailure(status: number, code: string | null, retryAfter: number | null): Failure {
  return (
    shared(status, code, retryAfter) ?? {
      kind: "other",
      text: `${productName()} could not look up the code (${status}). Try again.`,
    }
  );
}

export interface ApproveDetail {
  code?: string;
  notice_version?: string;
  org_domain?: string | null;
  domain?: string;
  permission?: string;
}

export function approveFailure(
  status: number,
  detail: ApproveDetail | null,
  retryAfter: number | null,
  mode: AccessMode | null = null,
): Failure {
  const code = detail?.code ?? null;
  const common = shared(status, code, retryAfter);
  if (common) return common;
  if (status === 409 && code === "notice_changed") {
    // ⚠️ Never send the version of the answer. This page shows the text of
    // its own bundle, so a version that the bundle does not hold would
    // accept a notice that the admin never read.
    return {
      kind: "notice_changed",
      text: "The data notice changed. Reload the page to read the new text, then connect again.",
    };
  }
  if (status === 409 && code === "name_taken") {
    return { kind: "name_taken", text: "That name is taken by another connection. Pick another name." };
  }
  if (status === 409 && code === "domain_mismatch") {
    const org = detail?.org_domain ? ` Your organization is ${detail.org_domain}.` : "";
    return {
      kind: "domain_mismatch",
      text: `The ${programName()} named another company domain.${org} Tick the second confirm to go on.`,
      domain: detail?.domain,
      orgDomain: detail?.org_domain ?? undefined,
    };
  }
  if (status === 422 && code === "bad_name") {
    return { kind: "bad_name", text: NAME_HELP };
  }
  if (status === 403 && code === "access_manage_needed") {
    const permission = detail?.permission ?? "admin:access:manage";
    if (mode === "everyone") {
      return {
        kind: "access_manage_needed",
        text:
          `A stored rule exists for this name. Choosing Everyone clears it, and that needs the permission ${permission}. ` +
          "You do not hold it. An admin who holds it can open it for you. Or pick another choice.",
      };
    }
    return {
      kind: "access_manage_needed",
      text:
        `Choosing people needs the permission ${permission}. You do not hold it. ` +
        "An admin who holds it can open it for you. Or pick another choice.",
    };
  }
  return { kind: "other", text: `${productName()} could not approve this connection (${status}). Try again.` };
}

// ── The name ───────────────────────────────────────────────────────────────

/** The name rule of the gateway (`mcp.NAME_RE`). */
export const NAME_RE = /^[a-z0-9][a-z0-9-]{0,48}[a-z0-9]$/;

export const NAME_HELP =
  "Use 2 to 50 characters: lower case letters, digits and dashes. Start and end with a letter or a digit.";

export function nameProblem(name: string): string | null {
  return NAME_RE.test(name) ? null : NAME_HELP;
}

// ── The kind of program (BC-OP-4a, spec §3.8.15.6) ─────────────────────────

/** The kind of the Business Central on-premises program (`CONNECTOR_KINDS`). */
export const BC_KIND = "business-central";

/** The words of a kind. A kind with no entry shows as the server sent it. */
const KIND_LABEL: Record<string, string> = {
  tally: "TallyPrime",
  [BC_KIND]: "Business Central (on-premises)",
};

/** The member word for the kind of a local connector (UX_RUBRIC U2: not "Kind"). */
export const KIND_FACT_LABEL = "Connects to";

export function isBcKind(kind: string | null | undefined): boolean {
  return (kind ?? "").trim().toLowerCase() === BC_KIND;
}

/**
 * The short word of a kind, for a title: "Connect Tally from OFFICE-PC".
 * `KIND_LABEL` says "TallyPrime" and "Business Central (on-premises)", which
 * is longer than the owner's title, so this small table stays beside it.
 */
const KIND_SHORT: Record<string, string> = { tally: "Tally", [BC_KIND]: "Business Central" };

/**
 * LCJ-2 (task 5679): the title of the approval step. The kind comes from the
 * kind table, and the product from the brand layer. A kind with no entry
 * shows as the server sent it. With no kind, the title is the plain default.
 */
export function connectTitle(kind: string | null | undefined, machine: string | null | undefined): string {
  const k = (kind ?? "").trim();
  if (!k) return "Connect a computer";
  const what = KIND_SHORT[k.toLowerCase()] ?? k;
  const where = (machine ?? "").trim();
  return where ? `Connect ${what} from ${where}` : `Connect ${what}`;
}

/** The kind in words, for the approval screen and the connection sheet. */
export function kindLabel(kind: string | null | undefined): string {
  const k = (kind ?? "").trim();
  return KIND_LABEL[k.toLowerCase()] ?? k;
}

/** The placeholders of the Name and the Label fields, by kind. */
export function namePlaceholders(kind: string | null | undefined): { name: string; label: string } {
  return isBcKind(kind)
    ? { name: "bc-office", label: "Office BC" }
    : { name: "tally-office", label: "Office Tally" };
}

/** A name that passes the rule, from the machine name: `bc-<machine>` for the BC kind. */
export function suggestName(machine: string, kind?: string | null): string {
  const prefix = isBcKind(kind) ? "bc" : "tally";
  const slug = machine
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 40);
  const name = `${prefix}-${slug}`.replace(/-+$/g, "");
  return NAME_RE.test(name) ? name : prefix;
}

// ── Who may use it ─────────────────────────────────────────────────────────

export interface AccessChoice {
  value: AccessMode;
  label: string;
  description: string;
}

/**
 * What the console knows about the access rules (§3.9 d). `on`: the read
 * answered. `off`: 404, the org is off `INTEGRATION_ACCESS_ORGS`. `no_manage`:
 * 403, the rules are on and this admin lacks `admin:access:manage`.
 */
export type AccessState = "on" | "off" | "no_manage";

/** The state of an access read by its status, or null for a failed read. */
export function accessStateOf(status: number): AccessState | null {
  if (status >= 200 && status < 300) return "on";
  if (status === 404) return "off";
  if (status === 403) return "no_manage";
  return null;
}

/** `LINK_CONNECTOR_ORGS` holds the org: the boolean of the connections read. */
export function linkFlagOf(body: unknown): boolean {
  return (body as { link_connectors?: unknown } | null)?.link_connectors === true;
}

/** LNK-5: `LINK_DOWNLOAD_ON` is on: the boolean of the connections read. */
export function linkDownloadOf(body: unknown): boolean {
  return (body as { link_download?: unknown } | null)?.link_download === true;
}

/**
 * LNK-5: the address of the installer, on the public host of the link door
 * (LNK-Q4). The host comes from the brand layer. A brand with no such host
 * gives `null`, and the dialog draws no button.
 */
export function downloadUrl(b: Brand = brand()): string | null {
  return b.mcp_host ? `https://${b.mcp_host}/connectors/download/installer` : null;
}

/** CONN-11f: `LINK_DOWNLOAD_MACOS_ON` is on: the second boolean of the connections read. */
export function linkDownloadMacosOf(body: unknown): boolean {
  return (body as { link_download_macos?: unknown } | null)?.link_download_macos === true;
}

/** CONN-11f: the macOS package address, next to the Windows one. A query or a hash drops. */
export function macosDownloadUrl(windowsUrl: string): string {
  const cut = windowsUrl.search(/[?#]/);
  return `${cut === -1 ? windowsUrl : windowsUrl.slice(0, cut)}-macos`;
}

/**
 * "Only these people" comes first (§3.8.8). `chosen` needs
 * `admin:access:manage`, so an admin without it gets Admins only and Everyone.
 * An org off `INTEGRATION_ACCESS_ORGS` gets only Everyone (§3.9 d).
 */
export function accessChoices(state: AccessState): AccessChoice[] {
  const everyone: AccessChoice = {
    value: "everyone",
    label: "Everyone",
    description: "Each member whose role allows integrations.",
  };
  const admins: AccessChoice = {
    value: "admins",
    label: "Admins only",
    description: "Only members who manage integrations.",
  };
  if (state === "off") return [everyone];
  if (state === "no_manage") return [admins, everyone];
  return [
    {
      value: "chosen",
      label: "Only these people",
      description: "The teams and people that you pick. A member who joins later has no access.",
    },
    admins,
    everyone,
  ];
}

export interface ApproveForm {
  name: string;
  label: string;
  mode: AccessMode;
  groups: string[];
  people: string[];
  accepted: boolean;
  confirmOther: boolean;
  /** The admin agrees to replace the link row of the same name. */
  confirmReplace: boolean;
}

/**
 * LCJ-5: "Connect again" pairs a link row again. The form starts on that row's name and label, so
 * the approval replaces the row (behind the replace confirmation) and never adds a second one.
 * A name that no row holds, or a code of the other product (Tally against BC), keeps the
 * suggested form.
 */
export function reconnectForm(
  base: ApproveForm,
  rows: readonly Connection[] | null | undefined,
  name: string | null | undefined,
  kind: string | null | undefined,
): ApproveForm {
  if (!name) return base;
  const row = (rows ?? []).find(
    (r) =>
      r.kind === "mcp" &&
      r.detail?.transport === "link" &&
      r.detail?.name === name &&
      isBcKind(r.detail?.connector_kind) === isBcKind(kind),
  );
  return row ? { ...base, name, label: row.label ?? "" } : base;
}

/** The first state of the approval: Only these people, with the admin chosen. */
export function defaultForm(
  adminEmail: string,
  machine: string,
  access: AccessState,
  kind?: string | null,
): ApproveForm {
  const email = adminEmail.trim().toLowerCase();
  return {
    name: suggestName(machine, kind),
    label: "",
    mode: access === "on" ? "chosen" : access === "no_manage" ? "admins" : "everyone",
    groups: [],
    people: access === "on" && email ? [email] : [],
    accepted: false,
    confirmOther: false,
    confirmReplace: false,
  };
}

// ── A name that exists ─────────────────────────────────────────────────────

export type NameClash = { kind: "none" } | { kind: "url" } | { kind: "link"; machine: string };

/** The row of the same name: a link row may be replaced, a URL row may not. */
export function nameClash(name: string, rows: readonly Connection[]): NameClash {
  const hit = rows.find(
    (r) => r.kind === "mcp" && (r.detail?.name ?? (r.id.startsWith("mcp:") ? r.id.slice(4) : "")) === name,
  );
  if (!hit) return { kind: "none" };
  if (hit.detail?.transport === "link") return { kind: "link", machine: hit.detail?.machine?.trim() ?? "" };
  return { kind: "url" };
}

/**
 * The name of the program that runs on the customer's computer, in the brand
 * of this build ("Aroh Connector"). LCJ-2c (task 5869): every link screen says
 * this name, never "the program", "the connector" or "the machine".
 */
export function programName(): string {
  return `${productName()} Connector`;
}

/**
 * LCJ-6: the question and the cost of a move to a new computer. `clash.machine`
 * is the computer of the old row, and `newMachine` is the computer of the code.
 */
export function replaceWarning(
  clash: { kind: "link"; machine: string },
  name: string,
  newMachine: string,
): string {
  const old = clash.machine || name;
  return (
    `Replace ${old} with ${newMachine || "the new computer"}? ` +
    `The ${programName()} on ${old} stops until you connect it again. ` +
    "This form sets who may use it again."
  );
}

/** LCJ-6: a name that no row holds. `tally-office` then reads `tally-office-2`. */
export function freeName(name: string, rows: readonly Connection[] | null): string {
  if (nameClash(name, rows ?? []).kind === "none") return name;
  for (let n = 2; n < 100; n += 1) {
    const tail = `-${n}`;
    const next = `${name.slice(0, 50 - tail.length).replace(/-+$/g, "")}${tail}`;
    if (NAME_RE.test(next) && nameClash(next, rows ?? []).kind === "none") return next;
  }
  return name;
}

/** LCJ-6: the words of the "Change the companies" note on a connector row. */
export function companiesNote(): string {
  return (
    `The ${programName()} on that computer keeps the list of companies. ` +
    "Open its setup page on that computer, at http://127.0.0.1:8765/setup. " +
    "Choose the companies there. This page needs no change."
  );
}

/** A change of the form. A new name clears the replace tick, so it never carries over. */
export function editForm(form: ApproveForm, patch: Partial<ApproveForm>): ApproveForm {
  const renamed = patch.name !== undefined && patch.name !== form.name;
  return { ...form, ...patch, ...(renamed ? { confirmReplace: false } : {}) };
}

export const URL_CLASH_TEXT = "A connection with this name exists. Use another name.";

// ── The life of the code ───────────────────────────────────────────────────

export function isExpired(lookup: Pick<Lookup, "expires_at">, nowMs: number): boolean {
  if (!lookup.expires_at) return false;
  const end = new Date(lookup.expires_at).getTime();
  return !Number.isNaN(end) && nowMs >= end;
}

/** The time left as `m:ss`, or null after the end. */
export function countdown(lookup: Pick<Lookup, "expires_at">, nowMs: number): string | null {
  if (!lookup.expires_at) return null;
  const end = new Date(lookup.expires_at).getTime();
  if (Number.isNaN(end) || nowMs >= end) return null;
  const left = Math.ceil((end - nowMs) / 1000);
  return `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
}

export const EXPIRED_TEXT = "The code ended. Ask for a new code.";

export type ApproveBlock =
  | "expired"
  | "notice_stale"
  | "name"
  | "name_url"
  | "replace"
  | "rows_unknown"
  | "nobody"
  | "notice"
  | "other_domain";

export interface BlockContext {
  clash?: NameClash;
  expired?: boolean;
  /** The server holds a newer notice than this page shows. */
  noticeStale?: boolean;
  /** The connection list did not read, so a name clash is unknown. Fail closed. */
  rowsUnknown?: boolean;
}

/** Why Approve stays off, or null when it may go. */
export function approveBlock(
  form: ApproveForm,
  lookup: Lookup,
  access: AccessState,
  ctx: BlockContext = {},
): ApproveBlock | null {
  if (ctx.expired) return "expired";
  if (ctx.noticeStale) return "notice_stale";
  if (ctx.rowsUnknown) return "rows_unknown";
  if (nameProblem(form.name)) return "name";
  if (ctx.clash?.kind === "url") return "name_url";
  if (ctx.clash?.kind === "link" && !form.confirmReplace) return "replace";
  if (access === "on" && form.mode === "chosen" && form.groups.length === 0 && form.people.length === 0) {
    return "nobody";
  }
  if (!lookup.domain_matches && !form.confirmOther) return "other_domain";
  if (!form.accepted) return "notice";
  return null;
}

export interface ApproveBody {
  user_code: string;
  name: string;
  label?: string;
  access: RuleBody;
  notice_version: string;
  confirm_other_domain: boolean;
}

export function approveBody(code: string, form: ApproveForm): ApproveBody {
  const chosen = form.mode === "chosen";
  const body: ApproveBody = {
    user_code: normaliseCode(code) ?? code,
    name: form.name,
    access: {
      mode: form.mode,
      people: chosen ? [...form.people] : [],
      groups: chosen ? [...form.groups] : [],
    },
    notice_version: CONNECTOR_NOTICE_VERSION,
    confirm_other_domain: form.confirmOther,
  };
  const label = form.label.trim();
  if (label) body.label = label;
  return body;
}

export function successLine(machine: string): string {
  return `Waiting for ${machine}. Confirm the connection on that computer.`;
}
