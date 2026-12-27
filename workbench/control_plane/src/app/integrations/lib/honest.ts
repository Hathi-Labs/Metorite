// What the console may offer, and what it says when a write fails (task 4624).
//
// The walk of 2026-11-30 found screens that said more than was true: a member
// who cannot write saw every form, a refused delete read as done, a header value
// with no name went away in silence, and a name that existed was overwritten.
// These rules are pure, so `honest.test.ts` can hold each one.

import { describeFailure, detailText, readJsonBody } from "@/lib/apiError";

/** The one line a member who cannot write reads, in place of each form. */
export const ONLY_A_MANAGER = "Only an admin who manages integrations can add or change keys.";

export interface KeysGate {
  /** Add, configure, update and test. The gateway needs `integrations:manage`. */
  canWrite: boolean;
  /**
   * The counts and the "Connected" words come from the org's own rows. A member
   * who cannot read them would see the deployment's answer, so they see none.
   */
  showStatus: boolean;
}

export function keysGate(canRead: boolean, canManage: boolean): KeysGate {
  return { canWrite: canManage, showStatus: canRead };
}

/**
 * The tile that the desktop view opens by itself, once. After the member closes
 * the panel, nothing opens again (the old effect reopened it at once, so the
 * close button looked dead).
 *
 * `named` is a tile that the address names and that the view has not opened yet
 * (task 4575, `?service=whatsapp`). It opens at each width, over any selection.
 * It is the one pick, so after a close no other tile opens. A name that no tile
 * has changes nothing.
 */
export function autoPick(
  apis: readonly { service: string; configured: boolean }[],
  opts: { picked: boolean; selected: string | null; desktop: boolean; loading: boolean; named?: string | null },
): string | null {
  if (opts.loading || apis.length === 0) return null;
  if (opts.named && apis.some((a) => a.service === opts.named)) return opts.named;
  if (opts.picked || opts.selected || !opts.desktop) return null;
  return (apis.find((a) => !a.configured) ?? apis[0]).service;
}

export const SAVED_NOT_IN_CHAT = "Saved, not in chat";

/** No Test ran, so a stored key never reads "Connected". Connected says the same word. */
export const KEY_SAVED = "Key saved";

/** A public API that the company added. Nothing is stored for it. */
export const NO_KEY_NEEDED = "No key needed";

const ACCOUNT_SERVICES: ReadonlySet<string> = new Set(["github", "whatsapp", "zoho-crm"]);

export interface KeyRowState {
  /** True only for a row that is set up and that the product can use. */
  connected: boolean;
  /** The one word of the state: on a card, on a tile and in the panel. */
  word: string;
}

/**
 * The word of one row of the API keys view (task 4772). A custom API that the
 * chat cannot use (`chat_use.usable` false) never reads Connected, also when
 * its keys are saved. The panel shows the gateway's note under the word.
 */
export function keyRowState(api: {
  service?: string;
  configured: boolean;
  chat_use?: { usable: boolean };
  is_custom?: boolean;
  env_vars?: readonly unknown[];
  read_failed?: boolean;
  reconnect?: boolean;
}): KeyRowState {
  if (api.read_failed) return { connected: false, word: "Could not check" };
  // The same word as the row in Connected (`STATUS_LABEL`).
  if (api.reconnect) return { connected: false, word: "Needs reconnect" };
  if (!api.configured) return { connected: false, word: "Not set up" };
  if (api.chat_use && !api.chat_use.usable) {
    return { connected: false, word: SAVED_NOT_IN_CHAT };
  }
  if (needsNoKey(api)) return { connected: true, word: NO_KEY_NEEDED };
  // The service of an app or of an account is connected. A stored key is only saved.
  return { connected: true, word: ACCOUNT_SERVICES.has(api.service ?? "") ? "Connected" : KEY_SAVED };
}

/**
 * True for a custom API that needs no key (a public API). No key row can stand
 * for it, so the server's `configured` stands for its tile.
 */
export function needsNoKey(api: { is_custom?: boolean; env_vars?: readonly unknown[] }): boolean {
  return api.is_custom === true && (api.env_vars?.length ?? 0) === 0;
}

/** The words under the header fields when only one of the two is filled. */
export function headerPairError(name: string, value: string): string | null {
  const hasName = Boolean(name.trim());
  const hasValue = Boolean(value.trim());
  if (hasValue && !hasName) return "Give the header a name, such as Authorization.";
  if (hasName && !hasValue) return "Give the header a value, or clear the name.";
  return null;
}

/**
 * The server of the org that an add would replace, or null. A register with a
 * name that exists replaces its address and its saved header, so the form asks
 * first.
 */
export function replacedServer(name: string, existing: readonly string[]): string | null {
  const wanted = name.trim();
  return wanted && existing.includes(wanted) ? wanted : null;
}

/**
 * The names of the form's list, with the name that the gateway said is taken
 * (task 5186). The list can be stale, so a 409 `name_taken` adds the name,
 * and the form then shows the replace ask of task 4624. Null stays null.
 */
export function withTakenName(existing: readonly string[] | null, taken: string | null): readonly string[] | null {
  if (existing === null || !taken || existing.includes(taken)) return existing;
  return [...existing, taken];
}

export function replaceWarning(name: string): string {
  return (
    `A server named ${name} exists. Adding it again replaces its address, ` +
    "its saved header, its label, its description and any limit on the AI agents that use it. It also " +
    "sets the read-only switch as in this form, and turns a disabled server on."
  );
}

export const NAMES_UNKNOWN =
  "The list of your servers is not read yet, so this name cannot be checked. Wait, or try again.";

/**
 * True while "Add server" must stay off. `existing` is null while the list of
 * servers is not read: an add then could replace one with no question.
 */
export function addServerBlocked(opts: {
  headerName: string;
  headerValue: string;
  name: string;
  existing: readonly string[] | null;
  agreed: string | null;
}): boolean {
  if (headerPairError(opts.headerName, opts.headerValue) !== null) return true;
  if (opts.existing === null) return true;
  const replaces = replacedServer(opts.name, opts.existing);
  return replaces !== null && opts.agreed !== replaces;
}

/** The permission checks of the gateway name roles and permissions. Not for a screen. */
export const ROLE_REFUSAL = /\brole '[^']*' is not allowed|Required: \[|missing permission/i;

const CHECK_THE_FIELDS = "Some fields are missing or wrong. Check them and try again.";

/**
 * The sentence for a refused write. The gateway's own `detail` passes when it is
 * a sentence for the member, also on a 403: "An operator sets them" is the whole
 * answer, and the member may well have access to everything else. A role check, a
 * machine code, a 404 (it names an id) and each server fault get the shared
 * sentence. The raw body never reaches the screen.
 */
export function writeFailureText(status: number, body: string): string {
  const { value } = readJsonBody(body);
  if (status === 422 && Array.isArray(value?.detail)) return CHECK_THE_FIELDS;
  const detail = detailText(value?.detail);
  // A machine code is not a sentence.
  const sentence = detail.includes(" ") && !ROLE_REFUSAL.test(detail);
  if (sentence && status < 500 && status !== 401 && status !== 404) return detail;
  return describeFailure(status, body);
}
