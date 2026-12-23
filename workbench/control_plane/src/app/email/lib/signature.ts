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
    // A failed read keeps the forms that the session knows. With none, no
    // seed — the backend still signs the draft on save.
    return _cache.get(accountId) ?? NO_FORMS;
  }
}

/** The signature of new mail as plain text: the seed of each composer. */
export async function getSignatureText(
  accountId?: string | null,
): Promise<string> {
  return (await getSignatureForms(accountId)).new;
}

/** The last place at or before `limit` where `sig` stands on whole lines of
 *  `body`, or -1. A compact form can be a name only, and the member can write
 *  that name in a sentence. Those words are no signature. */
function lastOnLines(body: string, sig: string, limit = Infinity): number {
  if (!sig) return -1;
  for (let at = body.lastIndexOf(sig, limit); at >= 0; at = at ? body.lastIndexOf(sig, at - 1) : -1) {
    const before = body.slice(body.lastIndexOf("\n", at - 1) + 1, at);
    const after = body.slice(at + sig.length).split("\n", 1)[0];
    if ((at === 0 || !before.trim()) && !after.trim()) return at;
  }
  return -1;
}

/** The form that `body` holds and its place, or null. THE one rule of a held
 *  form: the opening text, the label and a change of From use it.
 *
 *  The last match above the quote counts, and the longest form wins, because
 *  the compact text can be the start of the full one. A mailbox with one form
 *  also counts a match in the quote, as its send does. */
function findHeld(body: string, forms: SignatureForms): { form: string; at: number } | null {
  const text = body || "";
  const { main, quoted } = splitQuotedText(text);
  // A signature can start with the line that starts a quote ("_____").
  const limit = quoted ? text.indexOf(quoted, main.length) : Infinity;
  for (const form of [...forms.held].sort((a, b) => b.length - a.length)) {
    let at = lastOnLines(text, form, limit);
    if (at < 0 && forms.held.length === 1) at = lastOnLines(text, form);
    if (at >= 0) return { form, at };
  }
  return null;
}

/** The form that `body` holds, or "" (`findHeld`). */
export function heldSignature(body: string, forms: SignatureForms): string {
  return findHeld(body, forms)?.form ?? "";
}

/** The text that the full composer opens with: what the server will send. A
 *  body that holds a form keeps it. Any other body gets the form of its kind.
 *
 *  `storedReply` is the text of a reply that the server holds, or of a sent
 *  reply that comes back. The server signs it as a reply, so it gets the
 *  reply form of the mode now, and nothing in `none`. Any other text is new
 *  mail. A mailbox with one form opens as it did before the kinds. */
export function openingBody(body: string, forms: SignatureForms, storedReply: boolean): string {
  if (findHeld(body, forms)) return body;
  const sig = storedReply ? forms.reply : forms.new;
  return forms.held.length > 1 ? signAboveQuote(body, sig) : appendSignature(body, sig);
}

/** Body with the signature appended (blank line between) — idempotent, so a
 *  re-seeded draft never accumulates copies. A composer calls `openingBody`. */
export function appendSignature(body: string, sig: string): string {
  if (!sig || lastOnLines(body || "", sig) >= 0) return body;
  const base = (body || "").replace(/\s+$/, "");
  return base ? `${base}\n\n${sig}` : sig;
}

/** Body with `sig` under the new text and above the quote, where the server
 *  puts it. */
function signAboveQuote(body: string, sig: string): string {
  if (!sig) return body;
  const { main, quoted } = splitQuotedText(body);
  const signed = appendSignature(main, sig);
  return quoted ? `${signed}\n\n${quoted}` : signed;
}

/** The body after a change of From, which makes a reply new mail (§23.3.6
 *  decision 8). The form that it holds becomes the `new` form of the next
 *  mailbox. A reply with none gets that form only when the reply form of the
 *  old mailbox is empty: the server adds it to new mail, so the member sees
 *  it first. In each other mailbox the member took the signature out, and
 *  the text stays. */
export function moveSignature(body: string, from: SignatureForms, to: SignatureForms): string {
  const held = findHeld(body, from);
  if (held) {
    const above = body.slice(0, held.at);
    const below = body.slice(held.at + held.form.length);
    return to.new ? above + to.new + below : (above + below).replace(/\s+$/, "");
  }
  return from.reply || !from.new ? body : signAboveQuote(body, to.new);
}

/** Body without the signature that it holds (`findHeld`), blank runs
 *  collapsed. Used to judge whether the user has actually written anything
 *  ("Draft" vs "Improve" in the AI bar) — the backend strips it again
 *  server-side. */
export function stripSignature(body: string, forms: SignatureForms): string {
  const b = body || "";
  const held = findHeld(b, forms);
  if (!held) return b;
  return (b.slice(0, held.at) + b.slice(held.at + held.form.length))
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

/** The seed for a fresh reply body: two blank lines to type into, then the
 *  signature — caret goes to the top (Gmail-style). "" when no signature. */
export function seededBody(sig: string): string {
  return sig ? `\n\n${sig}` : "";
}
