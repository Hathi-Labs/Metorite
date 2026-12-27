/**
 * The UX lint: the rules that check the WORDS, the ORDER and the WEIGHT of a
 * screen (task 5593, STU-UX-2).
 *
 * ## Why this exists
 *
 * `src/lib/theme/conformance.test.ts` checks colours, icons and controls in the
 * source. The `visual-review` skill captures a surface. Nothing checked what a
 * member reads on the screen. On 2026-12-08 the owner said that the harness
 * does not make sure that a screen follows the UX rules, and asked us to
 * "anneal that ability". This module is that check.
 *
 * ## The shape
 *
 * The rules read a SNAPSHOT: a plain tree of elements and text. Two producers
 * make one:
 *
 * - {@link parseHtml} reads static HTML. The fixtures and the unit tests use
 *   it, so the rules run in vitest with no browser and no DOM library.
 * - `uxLint.ts` walks the live DOM in Playwright. It adds the box of each
 *   element and a `truncated` flag, which only a layout engine can compute.
 *
 * The rules that need layout (U4, U5) put their decision in a pure function
 * ({@link decideAppFirst}, {@link decideCut}) that a test feeds with data.
 *
 * ## The markers a page can set
 *
 * - `data-ux="app"` marks the app's own content, and `data-ux="admin"` marks a
 *   settings, install or lifetime card (U4). With no marker, U4 reads the
 *   heading of each block (see {@link ADMIN_HEADING}).
 * - `data-ux-page="admin"` says that the whole page is an admin page, so U4
 *   does not apply.
 * - `data-ux="error"` marks an error state (U6). `role="alert"` counts too.
 * - `data-ux="receipt"` marks a step receipt of the assistant (U10, U11).
 * - `data-ux="member"` marks text that a member wrote, such as a task title
 *   (U16). A product word in it is the member's own.
 * - `data-ux-truncate="ok"` allows a cut name, for a narrow rail with a tip (U5).
 * - `data-ux-ignore` drops a subtree from every rule, for a code view that
 *   shows raw ids on purpose.
 * - `data-variant` comes from the shared `Button` (U7). Do not set it by hand.
 *
 * The rubric, with the rank and the fence of each rule, is
 * `workbench/control_plane/UX_RUBRIC.md`.
 */

// ---------------------------------------------------------------- snapshot --

export interface UxBox {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface UxNode {
  tag: string;
  attrs: Record<string, string>;
  children: UxChild[];
  /** Document coordinates. Only the browser snapshot has a box. */
  box?: UxBox;
  /** The layout cut the text with an ellipsis or a line clamp. Browser only. */
  truncated?: boolean;
  /** The computed padding-left of a field, in px. Browser only. */
  padLeft?: number;
}

export type UxChild = UxNode | string;

export interface UxSnapshot {
  root: UxNode;
  /** The first viewport. Only the browser snapshot has it. */
  viewport?: { width: number; height: number };
  /** The path of the page. Only the browser snapshot has it (U16). */
  path?: string;
}

export type UxRank = "P0" | "P1" | "P2" | "P3";

export interface UxFinding {
  rule: string;
  rank: UxRank;
  message: string;
  /** The text that broke the rule, cut to 120 characters. */
  evidence: string;
  /** A short path to the element, for example `main > section > h2`. */
  where: string;
}

export interface UxRule {
  id: string;
  title: string;
  /** One of the six owner rules of 2026-12-08, or a dated complaint. */
  source: string;
  rank: UxRank;
  check: (snap: UxSnapshot) => UxFinding[];
}

// ------------------------------------------------------------- the parser --

const VOID = new Set([
  "area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr",
]);
const RAW_TEXT = new Set(["script", "style"]);

const ENTITIES: Record<string, string> = {
  amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " ", hellip: "…",
  laquo: "«", raquo: "»", mdash: "—", ndash: "–", middot: "·", rarr: "→",
};

function decode(s: string): string {
  return s.replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/gi, (all, e: string) => {
    if (e[0] === "#") {
      const n = e[1] === "x" || e[1] === "X" ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10);
      return Number.isFinite(n) ? String.fromCodePoint(n) : all;
    }
    return ENTITIES[e.toLowerCase()] ?? all;
  });
}

function parseAttrs(src: string): Record<string, string> {
  const out: Record<string, string> = {};
  const re = /([^\s=/]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(src))) out[m[1].toLowerCase()] = decode(m[2] ?? m[3] ?? m[4] ?? "");
  return out;
}

/**
 * Read static HTML into a snapshot tree.
 *
 * ⚠️ A small parser, made for the fixtures and the tests. It handles tags,
 * attributes, void elements, comments, entities, and `<script>` and `<style>`.
 * It does not repair bad markup the way a browser does. A fixture must close
 * its tags.
 */
export function parseHtml(html: string): UxNode {
  const root: UxNode = { tag: "#root", attrs: {}, children: [] };
  const stack: UxNode[] = [root];
  const re = /<!--[\s\S]*?-->|<!doctype[^>]*>|<\/([a-zA-Z][\w-]*)\s*>|<([a-zA-Z][\w-]*)((?:[^>"']|"[^"]*"|'[^']*')*)>|[^<]+|</gi;
  let m: RegExpExecArray | null;
  while ((m = re.exec(html))) {
    const top = stack[stack.length - 1];
    const all = m[0];
    if (all.startsWith("<!")) continue;
    if (m[1]) {
      const tag = m[1].toLowerCase();
      for (let i = stack.length - 1; i > 0; i--) {
        if (stack[i].tag === tag) {
          stack.length = i;
          break;
        }
      }
      continue;
    }
    if (m[2]) {
      const tag = m[2].toLowerCase();
      const rawAttrs = m[3] ?? "";
      const node: UxNode = { tag, attrs: parseAttrs(rawAttrs.replace(/\/\s*$/, "")), children: [] };
      top.children.push(node);
      if (RAW_TEXT.has(tag)) {
        const end = html.toLowerCase().indexOf(`</${tag}`, re.lastIndex);
        re.lastIndex = end < 0 ? html.length : end;
        continue;
      }
      if (!VOID.has(tag) && !/\/\s*$/.test(rawAttrs)) stack.push(node);
      continue;
    }
    top.children.push(decode(all));
  }
  return root;
}

// --------------------------------------------------------------- the walk --

const IGNORED_TAGS = new Set([
  "code", "pre", "kbd", "samp", "textarea", "input", "select", "script", "style", "svg", "noscript", "template",
]);
const EDITOR_CLASS = /(^|\s)(cm-editor|cm-content|monaco-editor)(\s|$)/;

/** A subtree that no rule reads: code, an editor, a hidden element, an opt-out. */
export function isIgnored(n: UxNode): boolean {
  if (IGNORED_TAGS.has(n.tag)) return true;
  if ("data-ux-ignore" in n.attrs || "hidden" in n.attrs) return true;
  if (n.attrs["aria-hidden"] === "true") return true;
  if (/display\s*:\s*none/i.test(n.attrs.style ?? "")) return true;
  return EDITOR_CLASS.test(n.attrs.class ?? "");
}

const norm = (s: string) => s.replace(/\s+/g, " ").trim();
const cut = (s: string) => (s.length > 120 ? s.slice(0, 117) + "..." : s);

/** The visible text of a subtree, with ignored parts left out. */
export function textOf(n: UxNode): string {
  const parts: string[] = [];
  const go = (x: UxNode) => {
    for (const c of x.children) {
      if (typeof c === "string") parts.push(c);
      else if (!isIgnored(c)) go(c);
    }
  };
  if (!isIgnored(n)) go(n);
  return norm(parts.join(" "));
}

/** The text that sits directly in this element, not in a child element. */
function ownText(n: UxNode): string {
  return norm(n.children.filter((c): c is string => typeof c === "string").join(" "));
}

/** Visit each element that is not ignored, with its ancestors. */
function walk(root: UxNode, visit: (n: UxNode, path: UxNode[]) => void): void {
  const go = (n: UxNode, path: UxNode[]) => {
    if (isIgnored(n)) return;
    visit(n, path);
    const next = [...path, n];
    for (const c of n.children) if (typeof c !== "string") go(c, next);
  };
  go(root, []);
}

function pathOf(path: UxNode[], n: UxNode): string {
  return [...path, n]
    .filter((x) => x.tag !== "#root" && x.tag !== "html" && x.tag !== "body")
    .slice(-3)
    .map((x) => x.tag)
    .join(" > ");
}

function elementKids(n: UxNode): UxNode[] {
  return n.children.filter((c): c is UxNode => typeof c !== "string" && !isIgnored(c));
}

/** One finding for each element whose own text matches `test`. */
function eachOwnText(
  snap: UxSnapshot,
  rule: Pick<UxRule, "id" | "rank">,
  test: (text: string) => string | null,
  message: (hit: string) => string,
): UxFinding[] {
  const out: UxFinding[] = [];
  walk(snap.root, (n, path) => {
    const t = ownText(n);
    if (!t) return;
    const hit = test(t);
    if (hit) out.push({ rule: rule.id, rank: rule.rank, message: message(hit), evidence: cut(t), where: pathOf(path, n) });
  });
  return out;
}

// ------------------------------------------------------------------ U1 ----

const FILE_EXT =
  "ts|tsx|js|jsx|mjs|py|md|json|csv|tsv|pdf|png|jpe?g|gif|svg|webp|txt|ya?ml|html?|css|xlsx?|docx?|pptx?|zip|sql|sh|log|xml|ics|mp4|mp3";
const TLD = "com|org|net|io|in|ai|dev|app|co|uk|us|eu|gov|edu|info|biz|me|cloud|tech|so";

/**
 * Take out the tokens that look like ids and are not: an email, a URL, a
 * domain, a file name, a version, "e.g." and its friends.
 */
export function withoutAllowedTokens(text: string): string {
  return text
    .replace(/[\w.+-]+@[\w-]+(\.[\w-]+)+/g, " ")
    .replace(/\b(https?|ftp|mailto):\/?\/?\S+/gi, " ")
    .replace(/\bwww\.\S+/gi, " ")
    .replace(new RegExp(`\\b[\\w-]+(\\.[\\w-]+)*\\.(${FILE_EXT})\\b`, "gi"), " ")
    .replace(new RegExp(`\\b[a-z0-9-]+(\\.[a-z0-9-]+)*\\.(${TLD})\\b(/\\S*)?`, "gi"), " ")
    .replace(/\bv?\d+(\.\d+)+\b/gi, " ")
    .replace(/\b(e\.g|i\.e|etc|vs|a\.m|p\.m|approx|incl)\./gi, " ");
}

const SNAKE = /\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b/;
const DOTTED = /\b[a-z][a-z0-9_]*(?::[a-z0-9_]+)?(?:\.[a-z0-9_]+)+\b/;
const COLON_ID = /\b[a-z][a-z0-9_]*:[a-z0-9_]+\b/;

/** The first snake_case or dotted id in the text, or null. */
export function findRawId(text: string): string | null {
  const t = withoutAllowedTokens(text);
  for (const re of [SNAKE, DOTTED, COLON_ID]) {
    const m = re.exec(t);
    if (m) return m[0];
  }
  return null;
}

// ------------------------------------------------------------------ U2 ----

/**
 * Internal terms that a member never needs. Each pattern is chosen so that
 * ordinary prose passes. "What kind of report" passes, because only a
 * label fails: "Kind" at the start of a text, or "kind:". "Kind regards"
 * passes too.
 */
export const RAW_TERMS: { term: string; re: RegExp }[] = [
  { term: "ops:", re: /\bops:/i },
  { term: "Kind", re: /^\s*(?:[Kk]ind:|Kind\b(?!\s+(of|regards)\b))/ },
  { term: "Action sets", re: /\baction sets?\b/i },
  { term: "View sources", re: /\bView sources\b/ },
  { term: "slug", re: /\bslugs?\b/i },
  { term: "manifest", re: /\bmanifests?\b/i },
  { term: "« »", re: /[«»]/ },
  // LCJ-2 (task 5679): the words of the connector dialog and setup page.
  // MCP and port are right on the MCP pages and the mail form, so the dialog test fences them.
  { term: "local connector", re: /\blocal connectors?\b/i },
  { term: "registry name", re: /\bregistry names?\b/i },
  { term: "pair", re: /\bpair(?:s|ed|ing)?\b(?!\s+of\b)/i },
  // INT-SHAPE (task 6557): a member talks to one assistant (D99), so no screen compares agents.
  { term: "which agent has what", re: /\bwhich agent has\b/i },
  { term: "skill families", re: /\b(?:skill|tool) famil(?:y|ies)\b/i },
  { term: "agent scope", re: /\bagent scope\b/i },
  { term: "tool context", re: /\btool context\b/i },
];

export function findRawTerm(text: string): string | null {
  for (const t of RAW_TERMS) if (t.re.test(text)) return t.term;
  return null;
}

// ------------------------------------------------------------------ U3 ----

const NONE_ROW = /(^|[\s:])none(\s+yet)?\.?$/i;

// ------------------------------------------------------------------ U4 ----

/**
 * The heading words of an admin card. U4 falls back to these when a block
 * carries no `data-ux` marker.
 */
export const ADMIN_HEADING =
  /\b(install(ed|ation)?|uninstall|settings|set ?up|lifetime|version|permissions|about this app|app details|configur(e|ation))\b/i;

export interface UxBlock {
  kind: "app" | "admin";
  /** The place in document order. */
  order: number;
  /** The top edge in document coordinates, when a layout exists. */
  top?: number;
  label: string;
}

/**
 * U4's decision. Returns the reason the page fails, or null.
 *
 * With a layout (each block has a top and the viewport is known): the app's
 * content must start in the first viewport, and no admin block may sit above
 * it. Without a layout: the first block in document order must be app content.
 * A page with no app block at all is not an app page, so it passes.
 */
export function decideAppFirst(blocks: UxBlock[], viewportHeight?: number): string | null {
  const apps = blocks.filter((b) => b.kind === "app");
  const admins = blocks.filter((b) => b.kind === "admin");
  if (!apps.length || !admins.length) return null;
  const layout = viewportHeight !== undefined && blocks.every((b) => b.top !== undefined);
  if (layout) {
    const firstApp = Math.min(...apps.map((b) => b.top as number));
    if (firstApp >= (viewportHeight as number)) return "the app's own content starts below the first viewport";
    const above = admins.find((b) => (b.top as number) < firstApp);
    return above ? `the admin card "${above.label}" sits above the app's own content` : null;
  }
  const first = [...blocks].sort((a, b) => a.order - b.order)[0];
  return first.kind === "admin" ? `the admin card "${first.label}" comes before the app's own content` : null;
}

function blocksOf(root: UxNode): { blocks: UxBlock[]; adminPage: boolean } {
  const blocks: UxBlock[] = [];
  let adminPage = false;
  let order = 0;
  const go = (n: UxNode) => {
    if (isIgnored(n)) return;
    order += 1;
    if (n.attrs["data-ux-page"] === "admin") adminPage = true;
    const mark = n.attrs["data-ux"];
    if (mark === "app" || mark === "admin") {
      blocks.push({ kind: mark, order, top: n.box?.y, label: cut(textOf(n)).slice(0, 40) });
      return;
    }
    const heading = elementKids(n).find((c) => /^h[2-4]$/.test(c.tag));
    if (heading && /^(section|article|aside|div|header|details|form)$/.test(n.tag)) {
      const label = textOf(heading);
      blocks.push({ kind: ADMIN_HEADING.test(label) ? "admin" : "app", order, top: n.box?.y, label });
      return;
    }
    for (const c of n.children) if (typeof c !== "string") go(c);
  };
  go(root);
  return { blocks, adminPage };
}

// ------------------------------------------------------------------ U5 ----

export interface UxCut {
  text: string;
  /** The layout cut it (browser). */
  layoutCut: boolean;
  /** The text itself ends with an ellipsis (a static capture). */
  inkCut: boolean;
  /** A table cell, a grid row, an option, or `data-ux-truncate="ok"`. */
  allowed: boolean;
}

/**
 * U5's decision: is this a NAME that was cut where it could wrap?
 *
 * A progress word ("Loading…", "Saving…") is not a name. A long sentence is
 * not a name either. A cut inside a table cell, a grid row or an option, or
 * one that the page allows with `data-ux-truncate="ok"`, passes.
 */
const DIALOG_LABEL =
  /(^|\s)(more|open|save as|rename|move to|share|export|import|print|search|filter|options|edit|copy to|duplicate|add|new|choose|select|upload|browse)$/i;

export function decideCut(c: UxCut): boolean {
  if (c.allowed) return false;
  if (!c.layoutCut && !c.inkCut) return false;
  const t = norm(c.text).replace(/(…|\.\.\.)$/, "");
  if (!t) return false;
  // A progress line starts with an -ing verb: "Loading…", "Saving the file…".
  // "Billing Supp…" is a name: its second word takes a capital.
  const words = t.split(" ");
  if (/ing$/i.test(words[0]) && (words.length === 1 || /^[a-z]/.test(words[1]))) return false;
  // "Save as…" and "More…" say that a dialog or a menu opens. The ellipsis
  // is the convention, not a cut. Only a static capture needs this, because
  // the layout never reports those labels as cut.
  if (!c.layoutCut && DIALOG_LABEL.test(t)) return false;
  return t.split(" ").length <= 6;
}

const CUT_ALLOWED_TAGS = new Set(["td", "th", "option"]);
const CUT_ALLOWED_ROLES = new Set(["row", "gridcell", "cell", "option"]);

function cutAllowed(path: UxNode[], n: UxNode): boolean {
  return [...path, n].some(
    (x) => CUT_ALLOWED_TAGS.has(x.tag) || CUT_ALLOWED_ROLES.has(x.attrs.role ?? "") || x.attrs["data-ux-truncate"] === "ok",
  );
}

// ------------------------------------------------------------------ U6 ----

const ERROR_START = /^((we|i|mira) )?(error\b|failed\b|could ?n[o']t\b|could not\b|cannot\b|can't\b|something went wrong|unable to\b)/i;
const NEXT_STEP =
  /\b(try again|retry|reload|refresh|check|sign in|log in|contact|ask|open|go to|add|connect|reconnect|choose|select|enter|fix|update|install|wait|remove|change|use)\b/i;

function hasControl(n: UxNode): boolean {
  if (n.tag === "button" || n.tag === "a" || n.attrs.role === "button" || n.attrs.role === "link") return true;
  return elementKids(n).some(hasControl);
}

// ------------------------------------------------------------------ U8 ----

const PART_NOUNS =
  "parts|fields|blocks|objects|action sets|schemas|manifests|handlers|entities|ops|operations|hooks|bindings|slots";
const COUNT_FIRST = new RegExp(`\\b\\d+\\s+(?:internal\\s+)?(${PART_NOUNS})\\b`, "i");
const COUNT_LAST = new RegExp(`\\b(${PART_NOUNS})\\s*:\\s*\\d+\\b`, "i");

/** A count of internal parts, unless plain names follow it. */
export function findPartCount(text: string): string | null {
  for (const re of [COUNT_FIRST, COUNT_LAST]) {
    const m = re.exec(text);
    if (!m) continue;
    const after = text.slice(m.index + m[0].length);
    if (/^\s*[(:—-]\s*[A-Z]/.test(after)) continue;
    return m[0];
  }
  return null;
}

// ------------------------------------------------------------ U10 and U11 ----

const RECEIPT_TEXT = /^(Used|Ran|Called)\s+\S/;

function isReceipt(n: UxNode): boolean {
  return n.attrs["data-ux"] === "receipt" || RECEIPT_TEXT.test(textOf(n));
}

/**
 * "Used studio patch": a tool name with its underscores turned to spaces. A
 * tool name has two parts or more. "Used by marketing", "Ran out" and "Used
 * storage" are ordinary labels.
 */
export const TOOL_RECEIPT =
  /^(Used|Ran|Called)\s+(?!(the|a|an|your|this|my|our|by|in|out|on|for|to|at|up|with|from|as)\b)[a-z][a-z0-9]*([\s_][a-z0-9]+){1,4}\.?$/;

// ------------------------------------------------------------------ U12 ----

/**
 * Phrases that speak to a builder or a model, not to a member. They match
 * whole phrases, so "Door 4" and "Call Asha" pass. Keep the list tight.
 */
export const DEVELOPER_PHRASES: RegExp[] = [
  /\bthe door (refused|rejected|denied|blocked|returned|said)\b/i,
  /\b(change|fix|adjust|retry|repeat) the call to fit\b/i,
  /\bread its reason\b/i,
  /\bthe call (failed|was refused|was rejected|returned)\b/i,
  /\bbased_on\b/i,
  /\bpackage[ _]ids?\b/i,
  /\brefresh the page and (type|say|send) ["“']?continue\b/i,
  /\b(type|say|send) ["“']continue["”']/i,
];

/** The first developer phrase in the text, or null. */
export function findDeveloperWords(text: string): string | null {
  for (const re of DEVELOPER_PHRASES) {
    const m = re.exec(text);
    if (m) return m[0];
  }
  return null;
}

// ------------------------------------------------------------------ U13 ----

const FIELD_TAGS = new Set(["input", "textarea", "select"]);

/** Visit each element, input and svg included. Only an opt-out or a hidden part is skipped. */
function walkAll(root: UxNode, visit: (n: UxNode, path: UxNode[]) => void): void {
  const go = (n: UxNode, path: UxNode[]) => {
    if ("data-ux-ignore" in n.attrs || "hidden" in n.attrs || n.attrs["aria-hidden"] === "true" && !isIconNode(n)) return;
    visit(n, path);
    const next = [...path, n];
    for (const c of n.children) if (typeof c !== "string") go(c, next);
  };
  go(root, []);
}

const classes = (n: UxNode) => (n.attrs.class ?? "").split(/\s+/).filter(Boolean);
const isIconNode = (n: UxNode) => n.tag === "svg" || "data-icon" in n.attrs;

/** A field class that gives 1.75rem or more of left padding: pl-7, ps-8, px-10, pl-[2rem]. */
function hasIconRoom(cls: string[]): boolean {
  return cls.some((c) => {
    const m = /^(?:[a-z]+:)*(?:pl|ps|px)-(\d+(?:\.\d+)?|\[.+\])$/.exec(c);
    if (!m) return false;
    return m[1].startsWith("[") || parseFloat(m[1]) >= 7;
  });
}

/**
 * U13's decision on the markup: an absolute icon with a `left-*` class sits in
 * a wrapper beside a field, and the field has no class that gives it icon room.
 */
function iconOverFieldFindings(snap: UxSnapshot, rule: Pick<UxRule, "id" | "rank">): UxFinding[] {
  const out: UxFinding[] = [];
  walkAll(snap.root, (wrap, path) => {
    if (!classes(wrap).some((c) => /^(relative|absolute|fixed|sticky)$/.test(c))) return;
    const kids = wrap.children.filter((c): c is UxNode => typeof c !== "string");
    // A field and an icon are children of the wrapper, or one level down.
    const flat = kids.flatMap((k) => (k.tag === "label" || k.tag === "div" || k.tag === "span" ? [k, ...k.children.filter((c): c is UxNode => typeof c !== "string")] : [k]));
    const fields = flat.filter((k) => FIELD_TAGS.has(k.tag));
    const icons = flat.filter((k) => {
      const c = classes(k);
      return isIconNode(k) && c.includes("absolute") && c.some((x) => /^(?:[a-z]+:)*left-/.test(x));
    });
    if (!fields.length || !icons.length) return;
    for (const f of fields) {
      const cls = classes(f);
      let covered: boolean;
      const icon = icons[0];
      if (f.box && icon.box && f.padLeft !== undefined) covered = icon.box.x + icon.box.width - f.box.x > f.padLeft + 1;
      else covered = !hasIconRoom(cls);
      if (covered)
        out.push({
          rule: rule.id,
          rank: rule.rank,
          message: "An icon sits over the text of the field. Give the field left padding of 2rem (pl-8) or more.",
          evidence: cut(`${f.tag} class="${cls.join(" ")}"`),
          where: pathOf(path, f),
        });
    }
  });
  return out;
}

// ------------------------------------------------------------------ U15 ----

/** A class or style that sets text under 12 px: `text-[10px]`, `text-[11px]`, `font-size: 10px`. */
const SMALL_TEXT = /(?:^|[\s:])text-\[(\d+(?:\.\d+)?)px\]|font-size:\s*(\d+(?:\.\d+)?)px/g;

/** U15's decision on the markup: an element with its own text and a font size under 12 px. */
function smallTextFindings(snap: UxSnapshot, rule: Pick<UxRule, "id" | "rank">): UxFinding[] {
  const out: UxFinding[] = [];
  walk(snap.root, (n, path) => {
    const own = n.children.filter((c): c is string => typeof c === "string").join(" ").trim();
    if (!own) return;
    const sizes = [...`${n.attrs.class ?? ""} ${n.attrs.style ?? ""}`.matchAll(SMALL_TEXT)].map((m) => parseFloat(m[1] ?? m[2]));
    const px = sizes.find((v) => v < 12);
    if (px === undefined) return;
    out.push({
      rule: rule.id,
      rank: rule.rank,
      message: `The text is ${px} px. Use 12 px or more.`,
      evidence: cut(own),
      where: pathOf(path, n),
    });
  });
  return out;
}

// ------------------------------------------------------------------ U16 ----

/**
 * The GTD words that §9f.4 of `one_projects_app.md` replaced. "Waiting For" is
 * the old list name, so it matches with its capital F only. "Waiting for your
 * approval" is plain text and passes.
 */
export const GTD_WORDS: RegExp[] = [
  /\b(?:re-?)?clarif(?:y|ies|ied|ying)\b/i,
  /\bticklers?\b/i,
  /\bmind[ -]?sweep\b/i,
  /\bactionable\b/i,
  /\bsomeday\b/i,
  /\bWaiting[ -]For\b/,
  /\bnext physical\b/i,
  /\bnext actions?\b/i,
  /\btrigger list\b/i,
  /\bun-?snooze\b/i,
];

/** The first GTD word in the text, or null. */
export function findOldTaskWord(text: string): string | null {
  for (const re of GTD_WORDS) {
    const m = re.exec(text);
    if (m) return m[0];
  }
  return null;
}

/** Projects, My Day, and the pages that draw task cards. A snapshot with no path is checked. */
const TASK_PAGE = /^\/(?:$|(?:projects|tasks|calendar|chat)(?:\/|$))/;

/** Text that a member or the assistant wrote: a marked title, and a chat answer. */
const isWritten = (n: UxNode) => n.attrs["data-ux"] === "member" || classes(n).includes("cc-prose");

/** U16's decision: a GTD word in the product's own text, or in the hint of an empty field. */
function gtdWordFindings(snap: UxSnapshot, rule: Pick<UxRule, "id" | "rank">): UxFinding[] {
  if (snap.path !== undefined && !TASK_PAGE.test(snap.path)) return [];
  const out: UxFinding[] = [];
  walkAll(snap.root, (n, path) => {
    if ([...path, n].some(isWritten)) return;
    const field = FIELD_TAGS.has(n.tag);
    if (!field && [...path, n].some(isIgnored)) return;
    const text = field ? norm(n.attrs.placeholder ?? "") : ownText(n);
    const hit = findOldTaskWord(text);
    if (hit)
      out.push({
        rule: rule.id,
        rank: rule.rank,
        message: `"${hit}" is a method word. Use the plain word from \`viewTitles.ts\`.`,
        evidence: cut(text),
        where: pathOf(path, n),
      });
  });
  return out;
}

// ------------------------------------------------------------------ U14 ----

/** A class that makes the container a row (or a grid) at some width. */
const ROW_RULE = /^(?:(?:sm|md|lg|xl|2xl):)?(?:flex-row|grid-cols-\d+)$/;

/**
 * U14's decision on the markup: a container with `flex-col`, a nav sidebar
 * (a `nav` or `aside`, or `data-ux="sidebar"`) and a main as direct children,
 * and no class that turns the container into a row at a breakpoint.
 * A browser snapshot has boxes. Then a sidebar that sits above the main, with
 * both overlapping across the width, at a width of 768 or more, fails.
 */
function sidebarStackFindings(snap: UxSnapshot, rule: Pick<UxRule, "id" | "rank">): UxFinding[] {
  const out: UxFinding[] = [];
  walk(snap.root, (n, path) => {
    const kids = elementKids(n);
    const side = kids.find((k) => k.tag === "aside" || k.tag === "nav" || k.attrs["data-ux"] === "sidebar");
    const main = kids.find((k) => k.tag === "main" || k.attrs.role === "main" || k.attrs["data-ux"] === "main");
    if (!side || !main) return;
    let stacked: boolean;
    const w = snap.viewport?.width;
    if (side.box && main.box && w !== undefined) {
      const overlapX = Math.min(side.box.x + side.box.width, main.box.x + main.box.width) - Math.max(side.box.x, main.box.x);
      stacked = w >= 768 && side.box.y + side.box.height <= main.box.y + 1 && overlapX > Math.min(side.box.width, main.box.width) * 0.5 && side.box.width < w * 0.6;
    } else {
      const cls = classes(n);
      stacked = cls.includes("flex-col") && !cls.some((c) => ROW_RULE.test(c));
    }
    if (stacked)
      out.push({
        rule: rule.id,
        rank: rule.rank,
        message: "The sidebar of pages sits above the page. At a desktop width, put it beside the page.",
        evidence: cut(`${n.tag} class="${classes(n).join(" ")}"`),
        where: pathOf(path, n),
      });
  });
  return out;
}

// ---------------------------------------------------------------- the rules --

export const UX_RULES: UxRule[] = [
  {
    id: "U1",
    title: "No member-visible snake_case or dotted id",
    source: "few terms (owner, 2026-12-08)",
    rank: "P1",
    check(snap) {
      return eachOwnText(snap, this, findRawId, (hit) => `"${hit}" is an internal id. Write the plain name.`);
    },
  },
  {
    id: "U2",
    title: "No raw internal term",
    source: "few terms (owner, 2026-12-08)",
    rank: "P1",
    check(snap) {
      return eachOwnText(snap, this, findRawTerm, (hit) => `"${hit}" is an internal term. Say what it means to a member.`);
    },
  },
  {
    id: "U3",
    title: "No list of 3 or more rows that say None",
    source: "setup screens show the result (owner, 2026-12-08)",
    rank: "P2",
    check(snap) {
      const out: UxFinding[] = [];
      walk(snap.root, (n, path) => {
        const empty = elementKids(n).filter((c) => NONE_ROW.test(textOf(c)));
        if (empty.length >= 3)
          out.push({
            rule: this.id,
            rank: this.rank,
            message: `${empty.length} rows say "None". Hide the empty rows, or say once what is not set up.`,
            evidence: cut(empty.map(textOf).join(" | ")),
            where: pathOf(path, n),
          });
      });
      return out;
    },
  },
  {
    id: "U4",
    title: "The first viewport of an app page shows the app's own content",
    source: "app first, admin second (owner, 2026-12-08)",
    rank: "P1",
    check(snap) {
      const { blocks, adminPage } = blocksOf(snap.root);
      if (adminPage) return [];
      const why = decideAppFirst(blocks, snap.viewport?.height);
      return why
        ? [{ rule: this.id, rank: this.rank, message: `${why}. Put the app first and the admin card second.`, evidence: cut(blocks.map((b) => `${b.kind}:${b.label}`).join(" | ")), where: "page" }]
        : [];
    },
  },
  {
    id: "U5",
    title: "No name cut with an ellipsis where it could wrap",
    source: "cut names in the app grid (owner complaint, 2026-12-08)",
    rank: "P2",
    check(snap) {
      const out: UxFinding[] = [];
      walk(snap.root, (n, path) => {
        const t = ownText(n);
        if (!t) return;
        const c: UxCut = { text: t, layoutCut: !!n.truncated, inkCut: /(…|\.\.\.)$/.test(t), allowed: cutAllowed(path, n) };
        if (decideCut(c))
          out.push({ rule: this.id, rank: this.rank, message: "A name is cut. Let it wrap to two lines.", evidence: cut(t), where: pathOf(path, n) });
      });
      return out;
    },
  },
  {
    id: "U6",
    title: "Each error state names what to do",
    source: "errors explain what to do (owner, 2026-12-08)",
    rank: "P1",
    check(snap) {
      const out: UxFinding[] = [];
      const seen = new Set<UxNode>();
      walk(snap.root, (n, path) => {
        if (path.some((p) => seen.has(p))) return;
        const marked = n.attrs.role === "alert" || n.attrs["data-ux"] === "error";
        const t = marked ? textOf(n) : ownText(n);
        // One word alone ("Failed", "Error") is a status chip or a column
        // header, not an error message.
        if (!t || !(marked || (ERROR_START.test(t) && t.trim().includes(" ")))) return;
        seen.add(n);
        const scope = marked ? n : path[path.length - 1] ?? n;
        if (NEXT_STEP.test(marked ? t : textOf(scope)) || hasControl(scope)) return;
        out.push({ rule: this.id, rank: this.rank, message: "An error with no next step. Say what to do.", evidence: cut(t), where: pathOf(path, n) });
      });
      return out;
    },
  },
  {
    id: "U7",
    title: "At most one primary Button in a view",
    source: "one-click setup (owner, 2026-12-08)",
    rank: "P2",
    check(snap) {
      let view = snap.root;
      walk(snap.root, (n) => {
        if (n.tag === "dialog" || n.attrs.role === "dialog" || n.attrs.role === "alertdialog") view = n;
      });
      const primaries: UxNode[] = [];
      walk(view, (n) => {
        if (n.attrs["data-variant"] === "primary" && !("aria-pressed" in n.attrs)) primaries.push(n);
      });
      return primaries.length > 1
        ? [{ rule: this.id, rank: this.rank, message: `${primaries.length} primary buttons in one view. Keep one, and make the others secondary.`, evidence: cut(primaries.map(textOf).join(" | ")), where: view === snap.root ? "page" : "dialog" }]
        : [];
    },
  },
  {
    id: "U8",
    title: "No count of internal parts without plain words",
    source: "few terms (owner, 2026-12-08)",
    rank: "P2",
    check(snap) {
      return eachOwnText(snap, this, findPartCount, (hit) => `"${hit}" counts internal parts. Name what the member gets.`);
    },
  },
  {
    id: "U9",
    title: "One Recommended mark in a choice",
    source: 'the duplicate "(Recommended)" (owner complaint, 2026-12-08)',
    rank: "P2",
    check(snap) {
      const out: UxFinding[] = [];
      const groups = new Map<UxNode, string[]>();
      const isGroup = (x: UxNode) =>
        /^(fieldset|ul|ol|select|dialog)$/.test(x.tag) || /^(radiogroup|listbox|group|menu|dialog)$/.test(x.attrs.role ?? "") || x.attrs["data-ux"] === "choices";
      walk(snap.root, (n, path) => {
        const t = ownText(n);
        const hits = t.match(/\(recommended\)/gi)?.length ?? 0;
        if (!hits) return;
        if (hits > 1) {
          out.push({ rule: this.id, rank: this.rank, message: 'One label says "(Recommended)" twice.', evidence: cut(t), where: pathOf(path, n) });
          return;
        }
        const g = [...path].reverse().find(isGroup) ?? snap.root;
        groups.set(g, [...(groups.get(g) ?? []), t]);
      });
      for (const [, texts] of groups)
        if (texts.length > 1)
          out.push({ rule: this.id, rank: this.rank, message: `${texts.length} options say "(Recommended)". Mark one.`, evidence: cut(texts.join(" | ")), where: "choice" });
      return out;
    },
  },
  {
    id: "U10",
    title: "Receipts sit beside their step, not bunched at the bottom",
    source: "receipts bunched at the bottom (owner complaint, 2026-12-08)",
    rank: "P2",
    check(snap) {
      const out: UxFinding[] = [];
      walk(snap.root, (n, path) => {
        const kids = elementKids(n);
        let run = 0;
        for (let i = kids.length - 1; i >= 0 && isReceipt(kids[i]); i--) run += 1;
        if (run >= 3 && run < kids.length)
          out.push({
            rule: this.id,
            rank: this.rank,
            message: `${run} receipts sit together after the reply. Show each receipt beside the step it belongs to.`,
            evidence: cut(kids.slice(kids.length - run).map(textOf).join(" | ")),
            where: pathOf(path, n),
          });
      });
      return out;
    },
  },
  {
    id: "U11",
    title: "A step receipt says what happened, not the tool name",
    source: "plain AI copy (owner, 2026-12-08)",
    rank: "P1",
    check(snap) {
      return eachOwnText(snap, this, (t) => (TOOL_RECEIPT.test(t) ? t : null), (hit) => `"${hit}" names a tool. Say what the step did.`);
    },
  },
  {
    id: "U12",
    title: "No developer words in member text",
    source: "complaint 2026-12-08, developer text in a draft app page",
    rank: "P1",
    check(snap) {
      return eachOwnText(snap, this, findDeveloperWords, (hit) => `"${hit}" is a note for a builder or a model. Tell the member what happened and what to do.`);
    },
  },
  {
    id: "U13",
    title: "An icon does not cover the text of a field",
    source: "complaint 2026-12-08, the search icon over the word Search",
    rank: "P1",
    check(snap) {
      return iconOverFieldFindings(snap, this);
    },
  },
  {
    id: "U14",
    title: "The sidebar of pages sits beside the page at a desktop width",
    source: "complaint 2026-12-08, the side panel above the page",
    rank: "P2",
    check(snap) {
      return sidebarStackFindings(snap, this);
    },
  },
  {
    id: "U15",
    title: "No text under 12 px",
    source: "complaint 2026-12-10, the Calendar settings drop-down held too much small text in one place",
    rank: "P2",
    check(snap) {
      return smallTextFindings(snap, this);
    },
  },
  {
    id: "U16",
    title: "No GTD method word on a task surface",
    source: "plain words for a first-time user (one_projects_app.md §9f.4, 2026-12-23)",
    rank: "P1",
    check(snap) {
      return gtdWordFindings(snap, this);
    },
  },
];

/** Run every rule on a snapshot. */
export function lintSnapshot(snap: UxSnapshot, rules: UxRule[] = UX_RULES): UxFinding[] {
  return rules.flatMap((r) => r.check(snap));
}

/** Run every rule on static HTML. */
export function lintHtml(html: string, rules: UxRule[] = UX_RULES): UxFinding[] {
  return lintSnapshot({ root: parseHtml(html) }, rules);
}

/** One line for each finding, for a terminal or a notes file. */
export function formatFindings(name: string, findings: UxFinding[]): string {
  if (!findings.length) return `ux-lint ${name}: no findings`;
  return [
    `ux-lint ${name}: ${findings.length} finding(s)`,
    ...findings.map((f) => `  ${f.rank} ${f.rule} [${f.where}] ${f.message} Text: "${f.evidence}"`),
  ].join("\n");
}

/** Should a run with these findings fail? `UX_LINT=fail` blocks P0 and P1. */
export function lintBlocks(findings: UxFinding[], mode: string | undefined): boolean {
  if ((mode ?? "warn").toLowerCase() !== "fail") return false;
  return findings.some((f) => f.rank === "P0" || f.rank === "P1");
}
