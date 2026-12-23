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

/** The text of the signature for each kind of mail (WS-17 SG-5b). "" means
 *  that a mail of that kind carries none. */
export interface SignatureForms {
  new: string;
  reply: string;
  forward: string;
}

export const NO_FORMS: SignatureForms = { new: "", reply: "", forward: "" };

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
 *  unset or on a failure). An older gateway sends one text, so each kind has it. */
export async function getSignatureForms(
  accountId?: string | null,
): Promise<SignatureForms> {
  if (!accountId) return NO_FORMS;
  const hit = _cache.get(accountId);
  if (hit !== undefined) return hit;
  try {
    const s = await getAssistantSettings(accountId);
    const fresh =
      (s?.signature_text ?? "").trim() ||
      signatureHtmlToText((s?.signature || "").trim());
    const forms = {
      new: fresh,
      reply: s?.signature_text_reply?.trim() ?? fresh,
      forward: s?.signature_text_forward?.trim() ?? fresh,
    };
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
    [forms.new, forms.reply, forms.forward]
      .sort((a, b) => b.length - a.length)
      .find((f) => f && (body || "").includes(f)) ?? ""
  );
}

/** The text that the full composer opens with. A body that holds a form keeps
 *  it. Any other fresh body gets the signature of new mail.
 *
 *  `kept` is a text that a draft on the server holds, or that a send gives
 *  back. The server signs it by its kind, so nothing goes in: with no form in
 *  it, the member chose none. A mailbox with one form has no such choice, and
 *  its composer opens as it did before the kinds. */
export function openingBody(body: string, forms: SignatureForms, kept: boolean): string {
  if (heldSignature(body, forms)) return body;
  const oneForm = forms.reply === forms.new && forms.forward === forms.new;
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
