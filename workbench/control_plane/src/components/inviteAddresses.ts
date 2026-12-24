/**
 * The addresses of one invite, for the shared `InviteForm`.
 *
 * `OB-1c` (`onboarding.md` §8). The Get started card takes one or more
 * addresses in one field. Settings takes one. Both go through this module, so
 * the rule for "what is an address" exists once. The seat rules and the words
 * of each outcome stay in `app/settings/organization/lib/inviteSeat.ts`.
 */

import { memberExists, shouldStayOpen, type InviteOutcome } from "@/app/settings/organization/lib/inviteSeat";

/** The most addresses one Send takes. Each address is one call, one after the other. */
export const MAX_ADDRESSES = 20;

export interface ParsedAddresses {
  /** Each valid address once, in the order typed. The match ignores case. */
  valid: string[];
  /** Each token that holds no "@", as typed. */
  invalid: string[];
}

/** Split on comma, semicolon, space or new line. Drop empty tokens and repeats. */
export function parseAddresses(text: string): ParsedAddresses {
  const seen = new Set<string>();
  const valid: string[] = [];
  const invalid: string[] = [];
  for (const raw of text.split(/[\s,;]+/)) {
    const token = raw.trim();
    if (!token) continue;
    const key = token.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    // Settings tested only for an "@" before OB-1c. A token needs one with text on each side.
    const at = token.indexOf("@");
    if (at > 0 && at < token.length - 1) valid.push(token);
    else invalid.push(token);
  }
  return { valid, invalid };
}

/**
 * Whether Send may run for this text. One address (Settings) keeps the rule it
 * always had: the text holds an "@". Many addresses (the card) need each token valid.
 */
export function canSend(text: string, multi: boolean): boolean {
  if (!multi) return text.includes("@");
  const { valid, invalid } = parseAddresses(text);
  return valid.length > 0 && invalid.length === 0 && valid.length <= MAX_ADDRESSES;
}

/** One line under the field when the text cannot be sent. Empty when it can. */
export function addressHint(text: string): string {
  const { valid, invalid } = parseAddresses(text);
  if (invalid.length > 0) return `Not an email address: ${invalid.join(", ")}`;
  if (valid.length > MAX_ADDRESSES) return `Invite at most ${MAX_ADDRESSES} people at a time.`;
  return "";
}

export type ResultTone = "success" | "warning" | "destructive";

/**
 * The tone of one result line. A refusal is destructive. A member whose
 * notification mail failed is a warning, because the member must tell them.
 * Every other member is success. The words stay in `inviteSeat.ts`.
 */
export function resultTone(outcome: InviteOutcome): ResultTone {
  if (!memberExists(outcome)) return "destructive";
  return shouldStayOpen(outcome) ? "warning" : "success";
}
