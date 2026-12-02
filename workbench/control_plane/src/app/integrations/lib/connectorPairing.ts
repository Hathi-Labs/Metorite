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

import { productName } from "@/lib/brand";

import { CONNECTOR_NOTICE_VERSION } from "./connectorNotice";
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
  /** The notice version that the server holds (409 `notice_changed`). */
  noticeVersion?: string;
}

function wait(seconds: number | null): string {
  if (seconds === null || !Number.isFinite(seconds) || seconds <= 0) return "Try again later.";
  const minutes = Math.ceil(seconds / 60);
  return `Try again in ${minutes} ${minutes === 1 ? "minute" : "minutes"}.`;
}

/** The refusals that the lookup and the approve share. Null for another. */
function shared(status: number, code: string | null, retryAfter: number | null): Failure | null {
  if (status === 404) {
    return { kind: "off", text: "Local connectors are not on for your organization." };
  }
  if (status === 429) {
    return { kind: "paused", text: `Too many wrong codes, so ${productName()} paused this form. ${wait(retryAfter)}` };
  }
  if (status === 503) {
    return { kind: "busy", text: `${productName()} is busy. Try again in a minute.` };
  }
  if (status === 422 && code === "wrong_code") {
    return {
      kind: "wrong",
      text: "Check the code. It is wrong, used or expired. Ask for a new code in the program on the machine.",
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
  permission?: string;
}

export function approveFailure(
  status: number,
  detail: ApproveDetail | null,
  retryAfter: number | null,
): Failure {
  const code = detail?.code ?? null;
  const common = shared(status, code, retryAfter);
  if (common) return common;
  if (status === 409 && code === "notice_changed") {
    return {
      kind: "notice_changed",
      text: "The data notice changed. Read it again, then approve.",
      noticeVersion: detail?.notice_version,
    };
  }
  if (status === 409 && code === "name_taken") {
    return { kind: "name_taken", text: "That name is taken by another connection. Pick another name." };
  }
  if (status === 409 && code === "domain_mismatch") {
    const org = detail?.org_domain ? ` Your organization is ${detail.org_domain}.` : "";
    return { kind: "domain_mismatch", text: `The program named another company domain.${org} Tick the second confirm to go on.` };
  }
  if (status === 422 && code === "bad_name") {
    return { kind: "bad_name", text: NAME_HELP };
  }
  if (status === 403 && code === "access_manage_needed") {
    const permission = detail?.permission ?? "admin:access:manage";
    return {
      kind: "access_manage_needed",
      text:
        `Choosing people needs the permission ${permission}. You do not hold it. ` +
        "An admin who holds it can open it for you. Or pick another choice.",
    };
  }
  return { kind: "other", text: `${productName()} could not approve this connector (${status}). Try again.` };
}

// ── The name ───────────────────────────────────────────────────────────────

/** The name rule of the gateway (`mcp.NAME_RE`). */
export const NAME_RE = /^[a-z0-9][a-z0-9-]{0,48}[a-z0-9]$/;

export const NAME_HELP =
  "Use 2 to 50 characters: lower case letters, digits and dashes. Start and end with a letter or a digit.";

export function nameProblem(name: string): string | null {
  return NAME_RE.test(name) ? null : NAME_HELP;
}

/** A name that passes the rule, from the machine name. */
export function suggestName(machine: string): string {
  const slug = machine
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 40);
  const name = `tally-${slug}`.replace(/-+$/g, "");
  return NAME_RE.test(name) ? name : "tally";
}

// ── Who may use it ─────────────────────────────────────────────────────────

export interface AccessChoice {
  value: AccessMode;
  label: string;
  description: string;
}

/**
 * "Only these people" comes first (§3.8.8). An org off
 * `INTEGRATION_ACCESS_ORGS` gets only Everyone (§3.9 d): the access read
 * answers null there.
 */
export function accessChoices(accessOn: boolean): AccessChoice[] {
  const everyone: AccessChoice = {
    value: "everyone",
    label: "Everyone",
    description: "Each member whose role allows integrations.",
  };
  if (!accessOn) return [everyone];
  return [
    {
      value: "chosen",
      label: "Only these people",
      description: "The teams and people that you pick. A member who joins later has no access.",
    },
    { value: "admins", label: "Admins only", description: "Only members who manage integrations." },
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
}

/** The first state of the approval: Only these people, with the admin chosen. */
export function defaultForm(adminEmail: string, machine: string, accessOn: boolean): ApproveForm {
  const email = adminEmail.trim().toLowerCase();
  return {
    name: suggestName(machine),
    label: "",
    mode: accessOn ? "chosen" : "everyone",
    groups: [],
    people: accessOn && email ? [email] : [],
    accepted: false,
    confirmOther: false,
  };
}

export type ApproveBlock = "name" | "nobody" | "notice" | "other_domain";

/** Why Approve stays off, or null when it may go. */
export function approveBlock(form: ApproveForm, lookup: Lookup, accessOn: boolean): ApproveBlock | null {
  if (nameProblem(form.name)) return "name";
  if (accessOn && form.mode === "chosen" && form.groups.length === 0 && form.people.length === 0) {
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

export function approveBody(
  code: string,
  form: ApproveForm,
  noticeVersion: string = CONNECTOR_NOTICE_VERSION,
): ApproveBody {
  const chosen = form.mode === "chosen";
  const body: ApproveBody = {
    user_code: normaliseCode(code) ?? code,
    name: form.name,
    access: {
      mode: form.mode,
      people: chosen ? [...form.people] : [],
      groups: chosen ? [...form.groups] : [],
    },
    notice_version: noticeVersion,
    confirm_other_domain: form.confirmOther,
  };
  const label = form.label.trim();
  if (label) body.label = label;
  return body;
}

export function successLine(machine: string): string {
  return `Waiting for ${machine}. The customer confirms there.`;
}
