// What the console may offer, and what it says when a write fails (task 4624).
//
// The walk of 2026-11-30 found screens that said more than was true: a member
// who cannot write saw every form, a refused delete read as done, a header value
// with no name went away in silence, and a name that existed was overwritten.
// These rules are pure, so `honest.test.ts` can hold each one.

import { describeFailure, detailText, readJsonBody } from "@/lib/apiError";

/** The one line a member who cannot write reads, in place of each form. */
export const ONLY_A_MANAGER = "Only an admin who manages integrations can add or change keys.";
export const ONLY_A_MANAGER_PLUGINS = "Only an admin who manages integrations can install or remove a plugin.";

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
 */
export function autoPick(
  apis: readonly { service: string; configured: boolean }[],
  opts: { picked: boolean; selected: string | null; desktop: boolean; loading: boolean },
): string | null {
  if (opts.picked || opts.selected || !opts.desktop || opts.loading || apis.length === 0) return null;
  return (apis.find((a) => !a.configured) ?? apis[0]).service;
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

export function replaceWarning(name: string): string {
  return `A server named ${name} exists. Adding it again replaces its address and its saved header.`;
}

/**
 * The sentence for a refused write. The gateway's own `detail` passes when it is
 * words, and a status code alone gets the shared sentence. The raw body never
 * reaches the screen.
 */
export function writeFailureText(status: number, body: string): string {
  const { value } = readJsonBody(body);
  if (status === 401 || status === 403) return describeFailure(status, body);
  const detail = detailText(value?.detail);
  // A machine code is not a sentence.
  if (detail && detail.includes(" ") && status < 500) return detail;
  return describeFailure(status, body);
}
