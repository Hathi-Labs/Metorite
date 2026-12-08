/**
 * LOOK-4b. The browser half of the text layout report (studio_layouts.md §11.6).
 *
 * The member's browser measures the first page of an app on the preview route, at 390 px and at
 * desktop width. This module builds the `LayoutReport` that `check_look` reads
 * (packages/acb_common/acb_common/studio_look.py). The key names match the Python model exactly.
 * The shared fixture tests/fixtures/studio_look_layout.json pins the shape on both sides.
 *
 * The module is pure. It reads a DOM tree and a `Measure`. jsdom has no layout, so a test injects
 * the sizes. Only a real browser gives true sizes: `rect`, `scrollWidth` and `clientWidth`.
 * Nothing here runs on the production box or sends an image (D127.2).
 */

export interface Box { left: number; right: number }

/**
 * A plain tree of the page. jsdom is not a dependency here, so the code reads this shape and not
 * the DOM. `fromDom` builds it in the browser. `source` keeps the real element for `browserMeasure`.
 */
export interface LNode {
  tag: string;
  attrs: Record<string, string>;
  /** The text nodes of this element only, white space joined. */
  ownText: string;
  /** All text under this element. */
  text: string;
  children: LNode[];
  parent: LNode | null;
  source?: unknown;
}
export interface Measure {
  rect(n: LNode): Box;
  scrollWidth(n: LNode): number;
  clientWidth(n: LNode): number;
}

export interface FirstElement { kind: "text" | "number" | "table" | "other"; text: string | null }
export interface EmptyState { view_id: string; sentences: number; actions: number }
export interface ViewportReport {
  overflow_nodes: number;
  scroll_x: boolean;
  scroll_x_outside_table: boolean;
  stat_tiles: number;
  first_element: FirstElement;
  empty_states_probed: boolean;
  empty_states: EmptyState[];
}
export interface LayoutReport { mobile_390: ViewportReport; desktop: ViewportReport }

/** One empty state that the browser opened. `node` holds the text and the actions of the state. */
export interface EmptyProbe { viewId: string; node: LNode }

/** Sub-pixel rounding gives a false hit below this many pixels. */
const TOLERANCE = 1;
const NUMBER_RE = /^[\s+\-\u2212]*[\p{Sc}]?\s*\d[\d.,\s]*(%|[a-zA-Z]{0,3})?$/u;

const isTable = (n: LNode): boolean => n.tag === "table" || n.attrs.role === "grid" || n.attrs.role === "table";
const isStrip = (n: LNode): boolean => "data-table-strip" in n.attrs || isTable(n);

function descendants(n: LNode): LNode[] {
  return n.children.flatMap((c) => [c, ...descendants(c)]);
}

function inStrip(n: LNode): boolean {
  for (let p: LNode | null = n; p; p = p.parent) if (isStrip(p)) return true;
  return false;
}

/** Build the tree of a real element. */
export function fromDom(el: Element, parent: LNode | null = null): LNode {
  const attrs: Record<string, string> = {};
  for (const a of Array.from(el.attributes)) attrs[a.name] = a.value;
  let own = "";
  for (const c of Array.from(el.childNodes)) if (c.nodeType === 3) own += c.textContent ?? "";
  const n: LNode = {
    tag: el.tagName.toLowerCase(),
    attrs,
    ownText: own.replace(/\s+/g, " ").trim(),
    text: (el.textContent ?? "").replace(/\s+/g, " ").trim(),
    children: [],
    parent,
    source: el,
  };
  n.children = Array.from(el.children).map((c) => fromDom(c, n));
  return n;
}

/** Text runs that sit outside the box of their parent. A table strip scrolls on its own. */
function countOverflow(root: LNode, m: Measure): number {
  let n = 0;
  for (const el of descendants(root)) {
    if (!el.parent || el.ownText === "" || inStrip(el)) continue;
    const a = m.rect(el);
    const b = m.rect(el.parent);
    if (a.right > b.right + TOLERANCE || a.left < b.left - TOLERANCE) n += 1;
  }
  return n;
}

function scrollFlags(root: LNode, m: Measure): { x: boolean; outside: boolean } {
  const width = m.clientWidth(root);
  const x = m.scrollWidth(root) > width + TOLERANCE;
  if (!x) return { x: false, outside: false };
  const outside = descendants(root).some((el) => !inStrip(el) && m.rect(el).right > width + TOLERANCE);
  return { x: true, outside };
}

/** A control, or a part of one. The label of a button is no content. */
function inAction(n: LNode): boolean {
  for (let p: LNode | null = n; p; p = p.parent) if (isAction(p)) return true;
  return false;
}

/** A title is a short run with no end mark. It is no sentence. */
const isShortLabel = (text: string): boolean => text.split(/\s+/).length < 3 && !/[.!?]$/.test(text);

/** True when a table sits in the block of this run. The short run then titles the table. */
function titlesTable(n: LNode, root: LNode): boolean {
  for (let p = n.parent; p && p !== root; p = p.parent) if (descendants(p).some(isTable)) return true;
  return false;
}

/**
 * The first thing a person reads: the first text run, the first number or a table. A control label
 * and the title of a table block are not content (LOOK-4b-2). Else a table in a titled card never
 * came first, and check 2 could never fail on it.
 */
function firstElement(root: LNode): FirstElement {
  for (const el of [root, ...descendants(root)]) {
    if (isTable(el)) return { kind: "table", text: null };
    if (el.ownText === "" || inAction(el)) continue;
    if (!("data-stat-value" in el.attrs) && !NUMBER_RE.test(el.ownText)
      && isShortLabel(el.ownText) && titlesTable(el, root)) continue;
    const num = "data-stat-value" in el.attrs || NUMBER_RE.test(el.ownText);
    return { kind: num ? "number" : "text", text: el.ownText };
  }
  return { kind: "other", text: null };
}

const isAction = (n: LNode): boolean =>
  n.tag === "button" || (n.tag === "a" && "href" in n.attrs) || n.attrs.role === "button";

/** The words of a node, without the label of an action. A button label is no sentence. */
function sentenceText(n: LNode): string {
  if (isAction(n)) return "";
  return [n.ownText, ...n.children.map(sentenceText)].filter(Boolean).join(" ");
}

function emptyState(p: EmptyProbe): EmptyState {
  const text = sentenceText(p.node);
  const sentences = text === "" ? 0 : (text.match(/[^.!?]+[.!?]*/g) ?? []).filter((s) => s.trim() !== "").length;
  return { view_id: p.viewId, sentences, actions: descendants(p.node).filter(isAction).length };
}

/**
 * Build one viewport. `emptyStates` is null when the browser did not open the empty states.
 * Then `empty_states_probed` is false and check 6 reads `not_measured`. An empty array means
 * the browser opened them all and found none.
 */
export function buildViewportReport(root: LNode, m: Measure, emptyStates: EmptyProbe[] | null): ViewportReport {
  const s = scrollFlags(root, m);
  return {
    overflow_nodes: countOverflow(root, m),
    scroll_x: s.x,
    scroll_x_outside_table: s.outside,
    stat_tiles: descendants(root).filter((n) => "data-studio-stat" in n.attrs).length,
    first_element: firstElement(root),
    empty_states_probed: emptyStates !== null,
    empty_states: (emptyStates ?? []).map(emptyState),
  };
}

/** The mark of one view in the empty pass (LOOK-4b-3). The app frame sets it only in that pass. */
export const VIEW_ATTR = "data-probe-view";
/** The mark of the shared empty box (`components/EmptyState.tsx`). */
export const EMPTY_ATTR = "data-empty-state";

/** True when any element carries the view mark. A frame with none opened no view. */
export function hasViewMark(root: LNode): boolean {
  return [root, ...descendants(root)].some((n) => VIEW_ATTR in n.attrs);
}

/**
 * The empty states of a page that the empty pass drew (LOOK-4b-3). Each marked view gives the
 * first empty box inside it. A view that draws no empty box, such as a form, gives no row. A view
 * id that the page draws twice gives one row.
 */
export function emptyProbes(root: LNode): EmptyProbe[] {
  const out: EmptyProbe[] = [];
  const seen = new Set<string>();
  for (const v of [root, ...descendants(root)]) {
    const id = v.attrs[VIEW_ATTR];
    if (id === undefined || seen.has(id)) continue;
    const box = descendants(v).find((n) => EMPTY_ATTR in n.attrs);
    if (!box) continue;
    seen.add(id);
    out.push({ viewId: id, node: box });
  }
  return out;
}

/** The server caps (`gateway/studio/layout_reports.py`). `layoutSend.test.ts` holds each pair equal. */
export const MAX_REPORT_BODY_BYTES = 16 * 1024;
export const MAX_EMPTY_STATES = 40;
export const MAX_FIRST_TEXT_CHARS = 300;

/**
 * LOOK-4c-2. The report inside the server caps, as a copy. A viewport with more than
 * `MAX_EMPTY_STATES` empty states says that it did not probe them. A cut list could pass check 6
 * on the rows that stayed. The first text is cut by code points, as the server counts them.
 */
export function capReport(report: LayoutReport): LayoutReport {
  const cap = (v: ViewportReport): ViewportReport => {
    const over = v.empty_states.length > MAX_EMPTY_STATES;
    const text = v.first_element.text;
    return {
      ...v,
      first_element: { ...v.first_element, text: text === null ? null : Array.from(text).slice(0, MAX_FIRST_TEXT_CHARS).join("") },
      empty_states_probed: over ? false : v.empty_states_probed,
      empty_states: over ? [] : v.empty_states,
    };
  };
  return { mobile_390: cap(report.mobile_390), desktop: cap(report.desktop) };
}

export function buildLayoutReport(mobile: ViewportReport, desktop: ViewportReport): LayoutReport {
  return { mobile_390: mobile, desktop };
}

/** The real-browser measure. Only a browser gives true numbers. */
export const browserMeasure: Measure = {
  rect: (n) => {
    const r = (n.source as Element).getBoundingClientRect();
    return { left: r.left, right: r.right };
  },
  scrollWidth: (n) => (n.source as Element).scrollWidth,
  clientWidth: (n) => (n.source as Element).clientWidth,
};
