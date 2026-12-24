/**
 * Quoted / trailing-mail detection, shared by the message viewer (collapse the
 * quote behind a "•••" toggle) and the composers (keep the quote OUT of the
 * editable body so it's never edited — or fed to the AI drafter — by mistake).
 *
 * A reply/forward carries the whole earlier conversation quoted underneath the
 * new text. These helpers split a body into the *new* content and the *quoted
 * trailing* chain. The quote is preserved verbatim — it's separated, not lost.
 */

/** Does `el` have a preceding `<hr>` sibling (Outlook draws one above the quoted
 *  header)?  Skips empty wrappers Outlook sometimes inserts. */
function hrBefore(el: Element): Element | null {
  let p: Element | null = el.previousElementSibling;
  while (p && p.tagName !== "HR" && (p.textContent ?? "").trim() === "") {
    p = p.previousElementSibling;
  }
  return p && p.tagName === "HR" ? p : null;
}

/** Find the element that begins the quoted/trailing portion, if any. Ordered by
 *  how reliable each provider's marker is. */
function findQuoteBoundary(body: HTMLElement): Element | null {
  // Outlook (web): an empty marker div sits right before the divider + quote.
  const append = body.querySelector("#appendonsend");
  if (append) return hrBefore(append) || append;

  // Outlook (desktop): the reply/forward header div; pull in a preceding <hr>.
  const outlook = body.querySelector("#divRplyFwdMsg");
  if (outlook) return hrBefore(outlook) || outlook;

  // Gmail: outer container (newer markup) or the quote wrapper.
  const gmail =
    body.querySelector(".gmail_quote_container") ||
    body.querySelector(".gmail_quote");
  if (gmail) return gmail;

  // Thunderbird.
  const moz = body.querySelector(".moz-cite-prefix");
  if (moz) return moz;

  // Apple Mail / generic cited blockquote.
  const cite = body.querySelector("blockquote[type='cite']");
  if (cite) return cite;

  // Outlook DESKTOP (the Word renderer) emits NO marker id at all — the reply
  // header is just a short block reading "From: … Sent/Date: … To/Subject: …",
  // usually inside a border-top wrapper. Corporate/academic senders live on
  // this client, and their RE: RE: chains rendered fully expanded because none
  // of the id/class detectors above ever matched. Same text heuristic as the
  // plain-text splitter, plus bare "On … wrote:" / "-- Original Message --"
  // headers whose provider classes a sanitising forwarder stripped. The
  // short-text cap keeps wrapper divs (whole-chain containers) from matching.
  for (const el of Array.from(body.querySelectorAll("div, p"))) {
    const t = (el.textContent ?? "").trim();
    if (t.length === 0 || t.length > 400) continue;
    const isHeaderBlock =
      /^From:\s/i.test(t) &&
      /\b(Sent|Date):/i.test(t) &&
      /\b(To|Subject):/i.test(t);
    const isWroteLine = /^On\b[\s\S]{0,200}\bwrote:\s*$/i.test(t);
    const isOriginalMessage = /^-{2,}\s*Original Message\s*-{2,}/i.test(t);
    if (isHeaderBlock || isWroteLine || isOriginalMessage) {
      // Prefer the bordered wrapper when the header is its only child, so the
      // divider line collapses along with the quote.
      const parent = el.parentElement;
      const target =
        parent && parent !== body && parent.childElementCount === 1
          ? parent
          : el;
      return hrBefore(target) || target;
    }
  }

  // A bare blockquote counts as a quote only when an attribution line comes
  // directly before it ("On … wrote:", or a From and Sent header). Many
  // newsletters and advisories indent with plain blockquotes and carry no
  // reply marker at all. The old fallback took the first one as a quote and
  // hid the whole body behind the toggle (owner report, 2026-10-28, #891).
  for (const bq of Array.from(body.querySelectorAll("blockquote"))) {
    if (bq === body.firstElementChild) continue;
    if (isAttribution(textBefore(bq))) return bq;
  }

  return null;
}

/** Up to `max` characters of the text that comes just before `el` in document
 *  order: its preceding siblings, then its parents' preceding siblings. */
function textBefore(el: Element, max = 400): string {
  let out = "";
  let node: Node | null = el;
  while (node && out.length < max) {
    let prev: Node | null = node.previousSibling;
    while (prev && out.length < max) {
      // A line break or an element ends a line, so "From: A<br>Sent: …"
      // keeps its fields apart for the header test.
      const text = prev.nodeName === "BR" ? "\n" : (prev.textContent ?? "");
      out = (prev.nodeType === 1 ? `${text}\n` : text) + out;
      prev = prev.previousSibling;
    }
    node = node.parentNode;
    if (!node || node.nodeName === "BODY") break;
  }
  return out.slice(-max);
}

/** Does `text` end with a reply attribution? */
export function isAttribution(text: string): boolean {
  const t = text.replace(/\u00a0/g, " ").trim();
  if (!t) return false;
  if (/\bwrote:\s*$/i.test(t)) return true;
  if (/-{2,}\s*Forwarded message\s*-{2,}\s*$/i.test(t)) return true;
  const tail = t.slice(-300);
  return /\bFrom:\s/i.test(tail) && /\b(Sent|Date):/i.test(tail);
}

/** Split raw HTML into the new content and the quoted trailing chain. Returns
 *  `quoted: null` when there's no quote (or splitting would leave nothing). */
export function splitQuotedHtml(raw: string): { main: string; quoted: string | null } {
  if (typeof window === "undefined" || typeof DOMParser === "undefined")
    return { main: raw, quoted: null };
  let doc: Document;
  try {
    doc = new DOMParser().parseFromString(raw, "text/html");
  } catch {
    return { main: raw, quoted: null };
  }
  const body = doc.body;
  if (!body) return { main: raw, quoted: null };
  const boundary = findQuoteBoundary(body);
  if (!boundary) return { main: raw, quoted: null };
  try {
    // Take the boundary node and everything after it (document order), keeping
    // wrapper structure intact — a Range handles the nested-wrapper case where
    // the quote header lives mid-way inside one big Outlook <div>.
    const range = doc.createRange();
    range.setStartBefore(boundary);
    range.setEnd(body, body.childNodes.length);
    const frag = range.cloneContents();
    range.deleteContents();
    const main = body.innerHTML;
    // If nothing meaningful is left outside the quote, don't collapse anything.
    const mainText = main.replace(/<[^>]*>/g, "").replace(/&nbsp;/gi, " ").trim();
    if (mainText.length === 0 && !/<img/i.test(main))
      return { main: raw, quoted: null };
    const holder = doc.createElement("div");
    holder.appendChild(frag);
    const quoted = holder.innerHTML;
    return { main, quoted: quoted.trim() ? quoted : null };
  } catch {
    return { main: raw, quoted: null };
  }
}

/** Plain-text markers that begin a quoted block. */
const TEXT_BOUNDARY: RegExp[] = [
  /^>/,
  /^\s*On\b.+\bwrote:\s*$/i,
  /^-{2,}\s*Original Message\s*-{2,}/i,
  /^-{2,}\s*Forwarded message\s*-{2,}/i,
  /^_{5,}\s*$/,
  /^From:\s.+\S/i,
];

/** Split a plain-text body into new content + quoted trailing chain. */
export function splitQuotedText(text: string): { main: string; quoted: string | null } {
  if (!text) return { main: text, quoted: null };
  const lines = text.split("\n");
  let idx = -1;
  // Scanned from line 0, NOT line 1. If the first line is already inside a quote
  // the whole body is one (a bare forward), and the `idx < 1` guard below then
  // returns it whole. Starting at 1 skipped that check, so such a body was cut
  // at its SECOND line: the first quoted line became "new content" — handed to
  // the AI drafter as the user's text, and shown uncollapsed in the viewer.
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (TEXT_BOUNDARY.some((re) => re.test(line))) {
      // "From:" alone is a weak signal — only treat it as a quote boundary when
      // it heads a header block (a nearby Sent/Date/To/Subject line follows).
      if (/^From:\s/i.test(line)) {
        const ahead = "\n" + lines.slice(i, i + 5).join("\n");
        if (!/\n(Sent|Date|To|Subject):/i.test(ahead)) continue;
      }
      idx = i;
      break;
    }
  }
  if (idx < 1) return { main: text, quoted: null };
  const main = lines.slice(0, idx).join("\n").replace(/\s+$/, "");
  if (!main.trim()) return { main: text, quoted: null };
  const quoted = lines.slice(idx).join("\n").trim();
  return { main, quoted: quoted ? quoted : null };
}

// ── The trailing quote block ────────────────────────────────────────────────
// The TypeScript copy of `trailing_quote_start` in the gateway (`quoting.py`,
// WS-17 SG-5a). The server asks "is this draft signed?" with it, so the two
// must agree: `signatureCases.json` holds both to one table.

const WROTE_LINE = /^\s*On\b.+\bwrote:\s*$/i;
const QUOTES_TO_THE_END: RegExp[] = [
  /^-{2,}\s*Original Message\s*-{2,}/i,
  /^-{2,}\s*Forwarded message\s*-{2,}/i,
  /^_{5,}\s*$/,
];

/** The index where the trailing quote block of `text` starts, or its length.
 *  A `>` line that the member put above new text is no trailing quote.
 *  `fromBlockQuotes`: a From and Sent block also quotes above a `>` block. */
export function trailingQuoteStart(text: string, fromBlockQuotes = false): number {
  const lines = text.split("\n");
  const blank = (i: number) => !lines[i].trim();
  let run = lines.length;
  while (run > 0 && (blank(run - 1) || lines[run - 1].startsWith(">"))) run--;
  while (run < lines.length && blank(run)) run++;
  if (run < lines.length) {
    let above = run - 1;
    while (above >= 0 && blank(above)) above--;
    if (above >= 0 && WROTE_LINE.test(lines[above])) run = above;
  }
  const start = lines.findIndex((line, i) => {
    if (i >= run) return true;
    if (QUOTES_TO_THE_END.some((re) => re.test(line))) return true;
    if (WROTE_LINE.test(line)) {
      return !(lines.slice(i + 1).find((l) => l.trim()) ?? "").startsWith(">");
    }
    return (fromBlockQuotes || run === lines.length) && /^From:\s/i.test(line) &&
      /\n(Sent|Date|To|Subject):/i.test("\n" + lines.slice(i, i + 5).join("\n"));
  });
  return start < 0 ? text.length : lines.slice(0, start).reduce((n, l) => n + l.length + 1, 0);
}

/** A line of a mail header in any language: `Von: Ravi`. */
const HEADER_LINE = /^\s*\*?\p{L}[^:\uff1a\n]{0,30}(?::(?:\*?\s|\*?$)|\uff1a)/u;
/** The first header line that a mail client puts above a quote, by its word
 *  for "From". */
const FROM_WORD = /^\s*\*?(?:from|von|de|da|van|från|fra|od|lähettäjä|feladó|kimden|gönderen|от|发件人|寄件者|差出人|보낸 사람)\s*[:\uff1a]/iu;
const HEADER_LINES = 4;

/** Where the new text of `text` ends: the trailing quote, or a mail header of
 *  four lines in a row, in any language. The copy of `_new_text_end` in the
 *  gateway (`signature.py`). */
export function newTextEnd(text: string): number {
  const end = trailingQuoteStart(text, true);
  let at = 0;
  let start = 0;
  let run = 0;
  for (const line of text.slice(0, end).split("\n")) {
    if (line.trim()) {
      if ((run ? HEADER_LINE : FROM_WORD).test(line)) {
        if (!run) start = at;
        run += 1;
        if (run === HEADER_LINES) return start;
      } else run = 0;
    }
    at += line.length + 1;
  }
  return end;
}

// ── The quote rule of an earlier signature (WS-17 SG-3d) ────────────────────
// The copy of `_earlier_end` and `_can_hold_a_quote` in `signature.py`. The
// rows n1 and up of `signatureCases.json` run both.

/** The zero of each script whose digits count: `_ZEROS` of `signature.py`. */
const ZEROS = "0\u0660\u06f0\u0966\u09e6\u0a66\u0ae6\u0b66\u0be6\u0c66\u0ce6\u0d66\u0e50\u0ed0\u0f20" +
  "\u1040\u17e0\uff10";
const DIGITS = new Map([...ZEROS].flatMap((zero) =>
  Array.from({ length: 10 }, (_, n) => [String.fromCharCode(zero.charCodeAt(0) + n), String(n)] as const)));
/** The lines of `text` with each digit as `0` to `9`, and with no mark of
 *  direction or of no width. */
const plainLines = (text: string) => text
  .replace(/[\u200b-\u200f\u202a-\u202e\u2066-\u2069]/g, "")
  .replace(/[\u0660-\u17e9\uff10-\uff19]/g, (c) => DIGITS.get(c) ?? c)
  .split("\n");

/** A colon that can end a label: not the one of `10:30` or `https://`. */
const LABEL_COLON = /(?:^|[^0-9])[:\uff1a](?!\/\/)|[:\uff1a](?![/0-9])/;
const ENDS_WITH_COLON = /[:\uff1a][\s*]*$/;
const DIGIT_OR_AT = /[0-9@]/;
const MAIL_ADDRESS = /[^\s@]@[^\s@]/;
/** `01/12/2026`, `2026-12-01`, or a year from 1990 to 2099. */
const DATE = /[0-9]{1,4}[./-][0-9]{1,2}[./-][0-9]{1,4}|(?:^|[^0-9])(?:199[0-9]|20[0-9]{2})(?![0-9])/;
/** `10:30`, `10.30` or `10h30`, and no part of `01.12.2026`. */
const CLOCK = /(?:^|[^0-9.])[0-9]{1,2}[:.h\uff1a][0-9]{2}(?!\.?[0-9])/;
/** `-----Mensaje original-----`, or a line of dashes. `--` alone is the mark
 *  above a signature. `*` counts only at both ends. `* * *` is one too. */
const isDivider = (line: string) => {
  const t = line.replace(/\s+/g, "");
  return t.length > 2 && /^(?:[-_=\u2013\u2014]{4}|\*{4})$/.test(t.slice(0, 2) + t.slice(-2));
};

/** The first line of an attribution that ends at line `i`, or -1. It ends with
 *  a colon and holds a digit or an `@`. A mail client can wrap it, so they can
 *  stand in one of the two lines directly above. */
function attribution(lines: string[], i: number): number {
  if (!ENDS_WITH_COLON.test(lines[i])) return -1;
  let first = -1;
  for (let at = i; at >= 0 && at > i - 3 && lines[at].trim(); at--) {
    if (DIGIT_OR_AT.test(lines[at])) first = at;
  }
  return first;
}

/** True when `above` can hold the header of a quote, by a shape or a fact:
 *  two lines in a row with a label, an attribution, a divider, a mail address,
 *  or a date and a clock time in three lines in a row. */
export function canHoldAQuote(above: string): boolean {
  let labels = 0;
  let seen: string[] = [];
  return plainLines(above).some((line, i, lines) => {
    if (!line.trim()) return false;
    labels = LABEL_COLON.test(line) ? labels + 1 : 0;
    seen = [...seen.slice(-2), line];
    return labels === 2 || isDivider(line) || attribution(lines, i) >= 0 || MAIL_ADDRESS.test(line) ||
      (seen.some((l) => DATE.test(l)) && seen.some((l) => CLOCK.test(l)));
  });
}

/** `newTextEnd` for an earlier signature. An attribution that
 *  `attribution` knows, directly above the last `>` block is a part of that quote. */
export function earlierEnd(text: string): number {
  const end = newTextEnd(text);
  if (text[end] !== ">") return end;
  const lines = plainLines(text.slice(0, end));
  let i = lines.length - 1;
  while (i >= 0 && !lines[i].trim()) i--;
  const start = i < 0 ? -1 : attribution(lines, i);
  return start < 0 ? end : text.split("\n").slice(0, start).reduce((n, l) => n + l.length + 1, 0);
}

/** `splitQuotedText`, cut where the trailing quote starts. So the words that
 *  the member wrote under a `>` line stay in `main`. */
export function splitTrailingQuote(text: string): { main: string; quoted: string | null } {
  const cut = trailingQuoteStart(text, true);
  const main = text.slice(0, cut).trimEnd();
  const quoted = text.slice(cut).trim();
  return main && quoted ? { main, quoted } : { main: text, quoted: null };
}
