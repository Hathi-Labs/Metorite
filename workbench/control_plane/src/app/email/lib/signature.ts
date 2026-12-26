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
import { canHoldAQuote, earlierEnd, splitTrailingQuote, trailingQuoteStart } from "./quoting";
import type { AssistantSettings, MailKind } from "./types";

/** The text of the signature for each kind of mail (WS-17 SG-5b). "" means
 *  that a mail of that kind carries none. */
export interface SignatureForms extends Record<MailKind, string> {
  /** Each form that a text of this mailbox can hold, in any reply mode. So a
   *  compact draft reads as signed after the mode changed to `full`. */
  held: string[];
  /** Each form from before the last edits, the longest first (SG-3d). A draft
   *  from before an edit holds one. `earlierAt` is its rule, and not the one
   *  of `held`. */
  earlier?: string[];
}

export const NO_FORMS: SignatureForms = { new: "", reply: "", forward: "", held: [] };

// Signatures rarely change within a session; cache per account so every
// composer open doesn't re-fetch the settings row.
const _cache = new Map<string, SignatureForms>();
// One number for each account. A save adds one, so a read that began before the
// save never puts the old forms back in the cache.
const _saves = new Map<string, number>();
const savesOf = (accountId: string) => _saves.get(accountId) ?? 0;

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

/** The forms that one settings answer names. */
function formsOf(s: AssistantSettings | undefined): SignatureForms {
  const text =
    (s?.signature_text ?? "").trim() ||
    signatureHtmlToText((s?.signature || "").trim());
  const reply = s?.signature_text_reply?.trim() ?? text;
  const forward = s?.signature_text_forward?.trim() ?? text;
  const known = [text, reply, forward, ...(s?.signature_texts_held ?? []).map((t) => t.trim())];
  return {
    new: text, reply, forward, held: [...new Set(known.filter(Boolean))],
    earlier: s?.signature_texts_earlier?.filter(Boolean),
  };
}

/** Drop the forms of a mailbox. A saved signature calls it at once, so a refresh
 *  that fails leaves no old signature behind (SG-3b). It answers the number of
 *  this save. */
export function dropSignatureForms(accountId: string): number {
  const save = savesOf(accountId) + 1;
  _cache.delete(accountId);
  _saves.set(accountId, save);
  return save;
}

/** Read the signature again after a save, so the next composer opens with the
 *  new one (SG-3b). `apply` gets the answer for the settings page. A later save
 *  makes the answer old, and then neither the cache nor the page takes it. */
export async function refreshSignatureForms(
  accountId: string, apply: (s: AssistantSettings) => void,
): Promise<void> {
  const save = dropSignatureForms(accountId);
  try {
    const s = await getAssistantSettings(accountId);
    if (save !== savesOf(accountId)) return;
    _cache.set(accountId, formsOf(s));
    apply(s);
  } catch {
    // The cache stays empty, so the next composer reads again.
  }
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
  const saves = savesOf(accountId);
  try {
    const s = await getAssistantSettings(accountId);
    const forms = formsOf(s);
    if (saves === savesOf(accountId)) _cache.set(accountId, forms);
    return forms;
  } catch {
    // A failed read keeps the forms that the session knows. With none, no
    // seed — the backend still signs the draft on save.
    return _cache.get(accountId) ?? NO_FORMS;
  }
}

// Two questions, and two rules (WS-17 SG-5b part 2).
//
// 1. "Is this text signed?" `heldSignature` answers as the server does.
//    Another answer shows a second signature, or hides one.
// 2. "Which words go?" `placeOf` answers for a change of From and for the
//    label. A mailbox with one form takes the first match that counts.
//
// Both read a match by `firstHeld`, the copy of `_first_held` in
// `signature.py`. `signatureCases.json` runs the two (task 6608).

/** White space and then the next word, on one line. The list of the white space
 *  is the one of the server, because `\s` differs between the two languages. */
const NEXT_WORD = /[ \t\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000]+([^ \t\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000\r\n]+)/uy;
/** A word of a contact line: an address, a link, a domain or a label. */
const CONTACT_WORD = /[@:/]|[\p{L}\p{N}]\.[\p{L}\p{N}]/u;
/** What makes the word before it a label: ":", "+" or a phone number of six
 *  digits or more, as in "m +91 98..." and "t 020 7946 0000". Before the number
 *  can stand up to three openers: "(", "|", "-" and the en and em dashes, as in
 *  "m (+91) 98..." and "m | 98...". A "+" after an opener needs the number too,
 *  so "replied - +2 more" is a sentence. */
const AFTER_LABEL = /[ \t\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000]+(?:[+:]|(?:[(|\u2013\u2014-][ \t\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000]*){0,3}\+?[0-9](?:[ \t\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000.()-]*[0-9]){5})/uy;

/** True when the sentence goes on at `end`: the next word has a small first
 *  letter, is no contact word, and is no label of a phone number. "Ravi Kumar
 *  Acme Ltd", "Ravi Kumar ravi@example.com" and "Ravi Kumar m 98450 12345" can
 *  be contact lines, so they stay signed. */
function goesOn(body: string, end: number): boolean {
  NEXT_WORD.lastIndex = end;
  const word = NEXT_WORD.exec(body)?.[1] ?? "";
  // Read after the `exec`, which moves `lastIndex` to the end of the word.
  AFTER_LABEL.lastIndex = NEXT_WORD.lastIndex;
  return /^\p{Ll}/u.test(word) && !CONTACT_WORD.test(word) && !AFTER_LABEL.test(body);
}

/** The index of the first match of `sig` that counts, or -1. A signature can
 *  be only a name. A form of one line does not count when the sentence goes on
 *  after it: "Ravi Kumar will call you". Each other match counts, as in
 *  "Thanks, Ravi Kumar" and "Ravi Kumar (mobile)". */
function firstHeld(body: string, sig: string): number {
  if (!sig) return -1;
  let at = body.indexOf(sig);
  if (sig.includes("\n")) return at;
  while (at >= 0 && goesOn(body, at + sig.length)) at = body.indexOf(sig, at + 1);
  return at;
}

/** True when only white space stands above the quote, and the match at `at`
 *  is the last text of `body`. The server signs such a body at its end. */
const signsAQuote = (body: string, start: number, at: number, sig: string) =>
  !body.slice(0, start).trim() && body[at - 1] === "\n" && !body.slice(at + sig.length).trim();

/** The form that the server counts as held by `body`, or "". The longest one,
 *  because the compact text can be the start of the full one. A mailbox with
 *  one form searches the whole body. A layout has more forms, and a form in
 *  the trailing quote does not count (`_held_at` in `signature.py`). */
export function heldSignature(body: string, forms: SignatureForms): string {
  const text = body || "";
  const now = heldNow(text, forms);
  return earlierHeld(text, forms, now)?.form ?? now;
}

/** What JavaScript and Python do not both read as white space. */
const ODD_SPACE = /[\ufeff\u0085\u001c-\u001f]/;

/** The place of an earlier form that ends the new text, or -1. The copy of
 *  `_earlier_place` in `signature.py`. A wrong match would drop the signature
 *  of now, so in doubt it is -1: words beside the form, no blank line above
 *  it, or a line above it that can be the header of a quote. */
function earlierAt(body: string, sig: string): number {
  if (!sig || ODD_SPACE.test(body)) return -1;
  const text = body.slice(0, earlierEnd(body)).trimEnd();
  if (!text.endsWith(sig)) return -1;
  const above = text.slice(0, text.length - sig.length);
  const certain = (!above.trim() || /\n[^\S\n]*\n[^\S\n]*$/.test(above)) && !canHoldAQuote(above);
  return certain ? above.length : -1;
}

/** The earlier form that `body` ends with, or null. A form of now (`now`)
 *  wins, but not when it is only a part of the earlier one. */
function earlierHeld(body: string, forms: SignatureForms, now: string) {
  for (const form of forms.earlier ?? []) {
    const at = now && !form.includes(now) ? -1 : earlierAt(body, form);
    if (at >= 0) return { form, at };
  }
  return null;
}

/** The form of now that the server counts as held by `text`, or "". */
function heldNow(text: string, forms: SignatureForms): string {
  const start = forms.held.length > 1 ? trailingQuoteStart(text) : Infinity;
  const holds = (sig: string) => {
    const at = firstHeld(text, sig);
    return at >= 0 && (at <= start || signsAQuote(text, start, text.lastIndexOf(sig), sig));
  };
  return [...forms.held].sort((a, b) => b.length - a.length).find(holds) ?? "";
}

/** The signature that a change of From replaces, and its place, or null: the
 *  form of now (`placeNow`), or the earlier one that the text ends with. */
function placeOf(body: string, forms: SignatureForms): { form: string; at: number } | null {
  const now = placeNow(body, forms);
  return earlierHeld(body, forms, now?.form ?? "") ?? now;
}

/** The place of the form of now, or null.
 *
 *  A mailbox with one form: the first match that counts (`firstHeld`). A name
 *  in the middle of a line stays, because the server adds a signature to that
 *  text.
 *
 *  A layout: the longest form and its last match, by four steps.
 *  - On whole lines, above the trailing quote.
 *  - Beside a greeting or a note there: "Thanks, <form>", "<form> (mobile)".
 *    A form of two or more lines is never part of a sentence, so any words
 *    can stand beside it. A name in the middle of a line stays, and so does a
 *    form in a `>` line.
 *  - On whole lines at the very end. An earlier mail with no `>` marks, pasted
 *    above the signature, makes the signature read as quoted. With words after
 *    it, the form is a part of that earlier mail, so it stays.
 *  - At the end of the last line of the new text: "Thanks <form>". */
function placeNow(body: string, forms: SignatureForms): { form: string; at: number } | null {
  if (forms.held.length <= 1) {
    const form = forms.held[0] ?? "";
    const at = firstHeld(body, form);
    return at < 0 ? null : { form, at };
  }
  const start = trailingQuoteStart(body);
  let atTheEnd: { form: string; at: number } | null = null;
  let lastLine: { form: string; at: number } | null = null;
  for (const form of [...forms.held].sort((a, b) => b.length - a.length)) {
    let beside: { form: string; at: number } | null = null;
    for (let at = body.lastIndexOf(form); at >= 0; at = at ? body.lastIndexOf(form, at - 1) : -1) {
      const before = body.slice(0, at).split("\n").at(-1) ?? "";
      const after = body.slice(at + form.length).split("\n", 1)[0];
      const whole = !before.trim() && !after.trim();
      if (whole && at <= start) return { form, at };
      const end = at + form.length;
      if (whole && !body.slice(end).trim()) atTheEnd ??= { form, at };
      if (at > start || before.startsWith(">")) continue;
      if (form.includes("\n") ||
        (/(^|[,:;–—-])\s*$/.test(before) && /^\s*(\([^()]*\))?\s*$/.test(after))) {
        beside ??= { form, at };
      }
      if (!body.slice(end, start).trim()) lastLine ??= { form, at };
    }
    // One form at a time: the compact text can be the start of the full one.
    if (beside) return beside;
  }
  return atTheEnd ?? lastLine;
}

/** The text that the full composer opens with: what the server will send. A
 *  body that the server counts as signed stays as it is. Any other body gets
 *  the form of its kind.
 *
 *  `kind` is what the server signs the mail as. In `none` mode, a reply and a
 *  forward get nothing. A mailbox with one form opens as it did before the
 *  kinds. */
export function openingBody(body: string, forms: SignatureForms, kind: MailKind): string {
  if (heldSignature(body, forms)) return body;
  const sig = forms[kind];
  return forms.held.length > 1 ? signAboveQuote(body, sig) : appendSignature(body, sig);
}

/** Body with the signature appended (blank line between) — idempotent, so a
 *  re-seeded draft never accumulates copies (`firstHeld`). A composer calls `openingBody`. */
export function appendSignature(body: string, sig: string): string {
  if (!sig || firstHeld(body || "", sig) >= 0) return body;
  const base = (body || "").replace(/\s+$/, "");
  return base ? `${base}\n\n${sig}` : sig;
}

/** Body with `sig` under the new text and above the quote, where the server
 *  puts it. */
function signAboveQuote(body: string, sig: string): string {
  if (!sig) return body;
  const { main, quoted } = splitTrailingQuote(body);
  const signed = main.trim() ? `${main.trimEnd()}\n\n${sig}` : sig;
  return quoted ? `${signed}\n\n${quoted}` : signed;
}

/** The body after a change of From, which makes a reply new mail (§23.3.6
 *  decision 8). The signature in it (`placeOf`) becomes the `kind` form of the
 *  next mailbox. A text with none gets that form only when the old mailbox
 *  gives none to a mail of `was`: the server adds it, so the member sees it
 *  first. In each other mailbox the text stays.
 *
 *  The new form goes in as plain text. `String.replace` reads `$$` and `$&`
 *  in it as patterns, and it changed such a signature. */
export function moveSignature(
  body: string, from: SignatureForms, to: SignatureForms,
  was: MailKind = "reply", kind: MailKind = "new",
): string {
  const old = placeOf(body, from);
  const sig = to[kind];
  if (old) {
    const above = body.slice(0, old.at);
    const below = body.slice(old.at + old.form.length);
    return sig ? above + sig + below : (above + below).replace(/\s+$/, "");
  }
  if (from[was] || !from.new || !sig || heldSignature(body, to)) return body;
  return body.trim() ? signAboveQuote(body, sig) : seededBody(sig);
}

/** Body without its signature (`placeOf`), blank runs collapsed. Used to judge
 *  whether the user has actually written anything ("Draft" vs "Improve" in the
 *  AI bar) — the backend strips it again server-side. */
export function stripSignature(body: string, forms: SignatureForms): string {
  const b = body || "";
  const old = placeOf(b, forms);
  if (!old) return b;
  return (b.slice(0, old.at) + b.slice(old.at + old.form.length))
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

/** The seed for a fresh reply body: two blank lines to type into, then the
 *  signature — caret goes to the top (Gmail-style). "" when no signature. */
export function seededBody(sig: string): string {
  return sig ? `\n\n${sig}` : "";
}

/** How a composer puts the form of `kind` in a text that has none yet. */
type Seed = (body: string, forms: SignatureForms, kind: MailKind) => string;

/** The seed of the inline reply: only an untouched box, never typed text. */
export const seedReply: Seed = (body, forms, kind) =>
  body.trim() ? body : seededBody(forms[kind]);

/** The kind of a mail from the mailbox `from`. A reply and a forward belong to
 *  the mailbox `home` of the mail that they answer. From any other mailbox
 *  they are new mail (§23.3.6 decision 8). */
export const kindFrom = (kind: MailKind, home: string, from: string): MailKind =>
  (from === home ? kind : "new");

/** The signature of one composer over its life: the seed of each open, and
 *  each change of From (WS-17 SG-5c). The full composer and the inline reply
 *  use this one copy.
 *
 *  Each open and each change is a turn, and it ends the turn before it. So a
 *  slow read of an ended turn writes nothing: not in the next reply, and not
 *  after the member went back to the first mailbox. */
export function createSignatureTurns(
  seed: Seed,
  write: (update: (body: string) => string) => void,
  read: typeof getSignatureForms = getSignatureForms,
) {
  let turn = 0;
  let home = "";
  let kind: MailKind = "new";
  let shown = ""; // the mailbox whose signature the text has
  let unseeded = false; // no read of this open ended yet
  /** Seed the text with the form of the mailbox `shown`. */
  const seedNow = async (fresh = false) => {
    const mine = ++turn;
    const forms = await read(shown, fresh);
    if (mine !== turn) return;
    unseeded = false;
    write((body) => seed(body, forms, kindFrom(kind, home, shown)));
  };
  return {
    /** The composer opened on `from`, with a mail of `as` in the mailbox `at`. */
    open(at: string, as: MailKind, from = at, fresh = false): Promise<void> {
      home = at;
      kind = as;
      shown = from;
      unseeded = true;
      return seedNow(fresh);
    },
    /** The composer closed, or it gave its text away. */
    end() {
      turn += 1;
    },
    /** The member chose the mailbox `next`. True when the text has its form
     *  now. False when nothing moved: the choice is the one of before, or a
     *  later turn took over. */
    async change(next: string): Promise<boolean> {
      if (!next) return false;
      if (next === shown) {
        // The mailbox that the text still has: a choice that waits ends. Only
        // a seed that this choice stopped is due.
        if (unseeded) await seedNow();
        else turn += 1;
        return false;
      }
      const mine = ++turn;
      const [old, forms] = await Promise.all([read(shown), read(next)]);
      if (mine !== turn) return false;
      const was = kindFrom(kind, home, shown);
      const as = kindFrom(kind, home, next);
      const bare = unseeded;
      unseeded = false;
      shown = next;
      write((body) => {
        const moved = moveSignature(body, old, forms, was, as);
        return bare ? seed(moved, forms, as) : moved;
      });
      return true;
    },
  };
}
