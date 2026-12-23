/**
 * Signature-in-body helpers for the composers.
 *
 * The signature lives IN the editable draft body (so upstream-synced drafts
 * show it, and the user can edit around it) instead of a separate preview
 * card. The composers seed the SERVER's plain-text rendering
 * (`signature_text` from the assistant settings) so the backend's idempotent
 * draft-signing recognises it byte-for-byte — a client-side re-derivation
 * could drift by whitespace and end up double-signed.
 */

import { getAssistantSettings } from "./api";
import { swapSignature } from "./mailbox";
import { splitQuotedText } from "./quoting";

/** The text of the signature for each kind of mail (WS-17 SG-5b). "" means
 *  that a mail of that kind carries none. */
export interface SignatureForms {
  new: string;
  reply: string;
  forward: string;
  /** Each form that a text of this mailbox can hold, in any reply mode. So a
   *  compact draft reads as signed after the mode changed to `full`. */
  held: string[];
}

export const NO_FORMS: SignatureForms = { new: "", reply: "", forward: "", held: [] };

// Signatures rarely change within a session; cache per account so every
// composer open doesn't re-fetch the settings row.
const _cache = new Map<string, SignatureForms>();

/** Client-side fallback rendering for older gateways that don't return
 *  `signature_text` — mirrors the server's html_to_text (br/block tags →
 *  newlines, tags stripped, entities unescaped, blank runs collapsed). */
export function signatureHtmlToText(html: string): string {
  let s = (html || "").replace(/<\s*br\s*\/?>/gi, "\n");
  s = s.replace(/<\/\s*(p|div|tr|li|h[1-6]|table)\s*>/gi, "\n");
  s = s.replace(/<[^>]+>/g, "");
  if (typeof document !== "undefined") {
    const el = document.createElement("textarea");
    el.innerHTML = s;
    s = el.value;
  }
  s = s.replace(/[ \t]+\n/g, "\n").replace(/\n{3,}/g, "\n\n");
  return s.trim();
}

/** Each form of the account's signature, from one cached read (all "" when
 *  unset or on a failure). An older gateway sends one text, so each kind has it.
 *
 *  `fresh` reads again and renews the cache. The signature can change during a
 *  session, so the pop-out of a stored draft does not trust the cache. */
export async function getSignatureForms(
  accountId?: string | null,
  fresh = false,
): Promise<SignatureForms> {
  if (!accountId) return NO_FORMS;
  const hit = fresh ? undefined : _cache.get(accountId);
  if (hit !== undefined) return hit;
  try {
    const s = await getAssistantSettings(accountId);
    const text =
      (s?.signature_text ?? "").trim() ||
      signatureHtmlToText((s?.signature || "").trim());
    const reply = s?.signature_text_reply?.trim() ?? text;
    const forward = s?.signature_text_forward?.trim() ?? text;
    const known = [text, reply, forward, ...(s?.signature_texts_held ?? []).map((t) => t.trim())];
    const forms = { new: text, reply, forward, held: [...new Set(known.filter(Boolean))] };
    _cache.set(accountId, forms);
    return forms;
  } catch {
    return NO_FORMS; // no seed — the backend still signs the draft on save
  }
}

/** The signature of new mail as plain text: the seed of each composer. */
export async function getSignatureText(
  accountId?: string | null,
): Promise<string> {
  return (await getSignatureForms(accountId)).new;
}

/** The form that `body` holds, or "". The longest one wins, because the
 *  compact text can be the start of the full one. */
export function heldSignature(body: string, forms: SignatureForms): string {
  return (
    [...forms.held]
      .sort((a, b) => b.length - a.length)
      .find((f) => (body || "").includes(f)) ?? ""
  );
}

/** The text that the full composer opens with. A body that holds a form keeps
 *  it. Any other fresh body gets the signature of new mail.
 *
 *  `kept` is a text that a draft on the server holds, or that a send gives
 *  back. The server signs it by its kind, so nothing goes in. A mailbox with
 *  one form in every mode (no layout) has no such choice, and its composer
 *  opens as it did before the kinds. */
export function openingBody(body: string, forms: SignatureForms, kept: boolean): string {
  if (heldSignature(body, forms)) return body;
  const oneForm =
    forms.held.length <= 1 && forms.reply === forms.new && forms.forward === forms.new;
  if (kept && !oneForm) return body;
  return appendSignature(body, forms.new);
}

/** Body with the signature appended (blank line between) — idempotent, so a
 *  re-seeded draft never accumulates copies. A composer calls `openingBody`. */
export function appendSignature(body: string, sig: string): string {
  if (!sig) return body;
  if ((body || "").includes(sig)) return body;
  const base = (body || "").replace(/\s+$/, "");
  return base ? `${base}\n\n${sig}` : sig;
}

/** The body after a change of From, which makes a reply new mail (§23.3.6
 *  decision 8). The form that it holds becomes the `new` form of the next
 *  mailbox. A reply with none, because the member chose none for replies,
 *  gets that form above the quote: the server adds it to new mail, so the
 *  member sees it first. */
export function moveSignature(body: string, from: SignatureForms, to: SignatureForms): string {
  const held = heldSignature(body, from);
  if (held) return swapSignature(body, held, to.new);
  if (from.reply || !from.new || !to.new) return body;
  const { main, quoted } = splitQuotedText(body);
  const signed = appendSignature(main, to.new);
  return quoted ? `${signed}\n\n${quoted}` : signed;
}

/** Body without the signature that it holds, in whichever form (first
 *  occurrence), blank runs collapsed. Used to judge whether the user has
 *  actually written anything ("Draft" vs "Improve" in the AI bar) — the
 *  backend strips it again server-side. */
export function stripSignature(body: string, forms: SignatureForms): string {
  const b = body || "";
  const sig = heldSignature(b, forms);
  if (!sig) return b;
  const idx = b.indexOf(sig);
  return (b.slice(0, idx) + b.slice(idx + sig.length))
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

/** The seed for a fresh reply body: two blank lines to type into, then the
 *  signature — caret goes to the top (Gmail-style). "" when no signature. */
export function seededBody(sig: string): string {
  return sig ? `\n\n${sig}` : "";
}
