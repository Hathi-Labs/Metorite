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

/** What a link or the chat gave the form to start with (OB-5). */
export interface InviteFill {
  /** One address, or one address on each line. */
  text: string;
  /** The display name. Only one address takes a name. */
  name: string;
  /** True when the text holds more than one token, valid or not. */
  many: boolean;
}

export const NO_FILL: InviteFill = { text: "", name: "", many: false };

/** A control, format or other character that no person sees. A line break is not one. */
const HIDDEN = /[^\P{C}\n\r\t]/u;
/** A character that draws nothing: a blank letter, a variation selector, a Braille blank. */
const BLANK = /[\p{Default_Ignorable_Code_Point}\u2800]/u;

/**
 * A name from a link, with each character that draws nothing taken out, so the
 * member sees all of what they save. The two joiners stay, because Indic scripts
 * and emoji need them.
 */
export function visibleName(name: string | undefined): string {
  const seen = [...(name ?? "").replace(/\s+/g, " ").trim()].filter((ch) => /[\u200c\u200d\ufe0f]/.test(ch) || !(/\p{C}/u.test(ch) || BLANK.test(ch)));
  // The cut counts whole characters, so it never splits an emoji.
  const text = seen.slice(0, 200).join("").trim();
  return /[^\s\u200c\u200d\ufe0f]/.test(text) ? text : "";
}

/**
 * The start of the form from filled text. The text is a suggestion that a model
 * or a link wrote, so the admin must SEE each address before they send.
 * A hidden character empties the fill. Each token gets its own line, so no run
 * of blank lines can push an address out of sight. One token that is no address
 * keeps the form for many, which names it and does not send.
 */
export function inviteFill(emails: string | undefined, name: string | undefined): InviteFill {
  const raw = emails ?? "";
  if (HIDDEN.test(raw) || BLANK.test(raw) || HIDDEN.test((name ?? "").trim())) return NO_FILL;
  // "Ann <ann@acme.test>" gives the word and the address.
  const { valid, invalid } = parseAddresses(raw.replace(/[<>"]/g, " "));
  const tokens = [...valid, ...invalid];
  const many = tokens.length > 1 || invalid.length > 0;
  return { text: tokens.join("\n"), name: many ? "" : visibleName(name), many };
}
