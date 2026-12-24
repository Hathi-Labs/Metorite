/**
 * The body of a chat email card: its toolbar edits and its preview gate
 * (task 5536).
 *
 * The body stays Markdown, because the gateway's converter
 * (`markdown_mail.mail_bodies`) makes both parts of the mail from it. The card
 * shows the HTML that the converter answers (`POST /email/markdown/preview`),
 * so the member sees the mail that the recipient gets. A Markdown editor in
 * the browser would parse by other rules: it reads `__init__` as bold and
 * writes `<` as `&lt;`. So the toolbar below adds marks to the text, and it
 * never parses or writes the whole body again.
 *
 * Pure, with no React. `mailBody.test.ts` is the fence.
 */

/** One edit of the text box: the new text and the new selection. */
export interface BodyEdit {
  text: string;
  start: number;
  end: number;
}

/** The mark of each inline style of the toolbar. */
export const INLINE_MARKS = { bold: "**", italic: "*" } as const;
export type InlineMark = keyof typeof INLINE_MARKS;

/**
 * Wraps the selection in a mark, or takes the mark off when the selection
 * already has it on both sides. An empty selection gets the two marks with
 * the caret between them.
 *
 * Leading and trailing spaces stay outside the marks, because `** bold**`
 * is no bold in Markdown.
 */
export function toggleInline(text: string, start: number, end: number, kind: InlineMark): BodyEdit {
  const mark = INLINE_MARKS[kind];
  const n = mark.length;
  let s = Math.min(start, end);
  let e = Math.max(start, end);
  // Off: the marks sit just outside the selection.
  if (text.slice(s - n, s) === mark && text.slice(e, e + n) === mark
      && !(kind === "italic" && (text[s - n - 1] === "*" || text[e + n] === "*"))) {
    return { text: text.slice(0, s - n) + text.slice(s, e) + text.slice(e + n), start: s - n, end: e - n };
  }
  while (s < e && /\s/.test(text[s])) s++;
  while (e > s && /\s/.test(text[e - 1])) e--;
  const inner = text.slice(s, e);
  const out = text.slice(0, s) + mark + inner + mark + text.slice(e);
  return { text: out, start: s + n, end: e + n };
}

/** The start of the line that holds `pos`. */
function lineStart(text: string, pos: number): number {
  return text.lastIndexOf("\n", pos - 1) + 1;
}

const BULLET = /^(\s*)[-*+] /;
const NUMBER = /^(\s*)\d{1,9}[.)] /;

/**
 * Makes each line of the selection a list item, or takes the list off when
 * each line already is one of that kind. A numbered list counts from 1. A
 * blank line in the selection stays blank.
 */
export function toggleList(text: string, start: number, end: number, kind: "bullet" | "number"): BodyEdit {
  const s = lineStart(text, Math.min(start, end));
  const endPos = Math.max(start, end);
  const nl = text.indexOf("\n", endPos > s && text[endPos - 1] === "\n" ? endPos - 1 : endPos);
  const e = nl === -1 ? text.length : nl;
  const lines = text.slice(s, e).split("\n");
  const marker = kind === "bullet" ? BULLET : NUMBER;
  const filled = lines.filter((l) => l.trim());
  const isOn = filled.length > 0 && filled.every((l) => marker.test(l));
  let i = 0;
  const next = lines.map((l) => {
    if (!l.trim()) return l;
    const bare = l.replace(BULLET, "$1").replace(NUMBER, "$1");
    if (isOn) return bare;
    i += 1;
    const lead = /^\s*/.exec(bare)?.[0] ?? "";
    return `${lead}${kind === "bullet" ? "- " : `${i}. `}${bare.slice(lead.length)}`;
  });
  const block = next.join("\n");
  // A list needs a blank line above it, or Markdown reads it as text.
  const before = text.slice(0, s);
  const gap = !isOn && before && !before.endsWith("\n\n") ? (before.endsWith("\n") ? "\n" : "\n\n") : "";
  const out = before + gap + block + text.slice(e);
  return { text: out, start: s + gap.length, end: s + gap.length + block.length };
}

/** The schemes that a link of a mail may have: the server allowlist (D-EM-70). */
export const LINK_SCHEMES = /^(?:https:\/\/|mailto:|tel:)/i;

/**
 * The address of a link, as the member typed it: `https://` is added to a
 * bare host. Null for an address that a mail cannot carry (`http:`,
 * `javascript:`, a space or a bracket that breaks the Markdown).
 */
export function linkAddress(raw: string): string | null {
  const v = raw.trim();
  if (!v || /[\s()<>]/.test(v)) return null;
  if (/^[a-z][a-z0-9+.-]*:/i.test(v)) return LINK_SCHEMES.test(v) ? v : null;
  if (/^[^@/]+@[^@/]+\.[^@/]+$/.test(v)) return `mailto:${v}`;
  return /^[^/]+\.[^/]+/.test(v) ? `https://${v}` : null;
}

/**
 * Makes the selection a link to `address`. With no selection the address is
 * its own words. `]` and `[` in the words get a backslash, so they cannot
 * close the link early.
 */
export function insertLink(text: string, start: number, end: number, address: string): BodyEdit {
  const s = Math.min(start, end);
  const e = Math.max(start, end);
  const words = (text.slice(s, e) || address.replace(/^mailto:/i, "")).replace(/([[\]])/g, "\\$1");
  const link = `[${words}](${address})`;
  return { text: text.slice(0, s) + link + text.slice(e), start: s + link.length, end: s + link.length };
}

// ── The preview gate ────────────────────────────────────────────────────────

/** The tags that the converter writes. Nothing else draws in the preview. */
export const PREVIEW_TAGS = [
  "p", "br", "strong", "em", "s", "ul", "ol", "li", "h1", "h2", "h3",
  "div", "span", "table", "thead", "tbody", "tr", "th", "td", "hr", "a",
];

/** A style that loads or runs something. The server drops it already
 *  (`signature._clean_style`). The card drops every style when one shows. */
export const STYLE_THAT_LOADS = /url\s*\(|expression\s*\(|@import|image-set\s*\(/i;

/**
 * Whether the card of this form sends text alone: a held card (a `no_egress`
 * run). The agent and the gateway set `held` on the form of a held card
 * (task 5536). A held new mail also has the held cap of 3,000 characters,
 * below the open cap, so a form of an older gateway still reads as held.
 *
 * ⚠️ `classes` is NOT a sign of a held card. A reply card carries `classes`
 * whenever `EMAIL_HELD_CARD_SEND` is on, or when it adds a Cc or a Bcc
 * (`reply_card.py`), and its act sends HTML (verify of task 5536, P1).
 */
export function sendsTextOnly(form: { held?: true; maxBody?: number }, openMax: number): boolean {
  if (form.held === true) return true;
  return typeof form.maxBody === "number" && form.maxBody < openMax;
}

// ── What the card shows ─────────────────────────────────────────────────────

/** The Markdown marks that the converter draws: bold, italic, code, a link,
 *  a heading, a list line, a quote or a table row. */
const MAIL_MARKS: readonly RegExp[] = [
  /\*\*[^*\n]+\*\*/, /__[^_\n]+__/, /(^|[\s(])\*[^*\s][^*\n]*\*/m, /(^|[\s(])_[^_\s][^_\n]*_(?=[\s).,!?]|$)/m,
  /`[^`\n]+`/, /\[[^\]\n]+\]\([^)\s]+\)/, /^\s{0,3}#{1,6}\s/m, /^\s{0,3}(?:[-*+]|\d{1,3}[.)])\s+\S/m,
  /^\s{0,3}>\s/m, /^\s*\|.*\|\s*$/m,
];

/**
 * True when *text* has a Markdown mark, so its preview differs from the text
 * (task 5909). A text with no mark is edited in place, with no preview: the
 * member reads and types the same words.
 */
export function hasMailMarks(text: string): boolean {
  return MAIL_MARKS.some((re) => re.test(text));
}

/** A preview of the gateway, and the body that it was made for. */
export interface PreviewOf {
  body: string;
  text: string;
  html: string | null;
}

/**
 * What the box "The email as it goes out" shows (review of task 5536, P1).
 *
 * - `as-written`: the last ask failed. The box shows the body as the member
 *   wrote it, never an older preview, because Send sends this body.
 * - `loading`: no preview yet. The box shows the body as written, muted, so
 *   the card never hides the text that Send sends.
 * - `html` or `text`: the preview. `stale` is true while the body changed
 *   after it, and the card dims it and says that it updates.
 */
export type Shown =
  | { kind: "as-written" }
  | { kind: "loading" }
  | { kind: "html" | "text"; stale: boolean };

export function shownFor(value: string, preview: PreviewOf | null, failed: boolean): Shown {
  if (failed) return { kind: "as-written" };
  if (!preview) return { kind: "loading" };
  const stale = preview.body !== value;
  return { kind: preview.html ? "html" : "text", stale };
}
