// ── Click the page (CRM-M10 WF-3b, task 6090) ──────────────────────────────
//
// The editor shows the page of the server in a frame. A member clicks a part of that page, and the
// editor shows the settings of that part only. This file holds the rules, with no React.
//
// Security. The frame gets `allow-same-origin` and NOTHING else, so the app can read which element is
// under the pointer. With no `allow-scripts`, no script and no inline handler of the page runs, and the
// CSP tag of the page stays. The app only listens: it writes nothing into the page but the scroll
// place, and it reads ids and class names only. A text of the form never becomes HTML of the app.
// Never add `allow-scripts` here: with `allow-same-origin` it would give the page the whole app.

import type { FormModel } from "./editorState";

/** The one right of the frame in the editor. Fences: `pagePick.test.ts`, `forms.test.tsx`, `e2e/crm-form-pick.spec.ts`. */
export const PICK_SANDBOX = "allow-same-origin";

/** The words of the page that are not a question. */
export type WordsPart = "headline" | "intro" | "button";

export type PagePick =
  | { kind: "question"; key: string }
  | { kind: "words"; part: WordsPart }
  | { kind: "look" }
  | { kind: "page" }
  | { kind: "consent" };

/** What a click on the page found: the settings to open, and the element to outline. */
export type Found = { pick: PagePick; box: Element | null };

const QUESTION = "f_";

/**
 * The part that holds `el`. The ids and the classes are the ones of `form_page.py` and `form_landing.py`.
 * The ground of the page, and the logo, are the look. A part of a landing page opens the Page card, because
 * the preview drops a part that is not ready, so a place in the page says nothing about the place in the list.
 */
export function pickOf(el: Element | null): Found | null {
  if (!el) return null;
  const row = el.closest(".f");
  if (row) {
    const input = row.querySelector(`[id^="${QUESTION}"]`);
    const key = input?.getAttribute("id")?.slice(QUESTION.length);
    if (key) return { pick: { kind: "question", key }, box: row };
    if (row.querySelector("#mk")) return { pick: { kind: "consent" }, box: row };
  }
  const words: [string, WordsPart][] = [["#send, .l-cta, .l-top a", "button"], ["h1", "headline"], [".intro", "intro"]];
  for (const [where, part] of words) {
    const box = el.closest(where);
    if (box) return { pick: { kind: "words", part }, box };
  }
  const notice = el.closest(".notice");
  if (notice) return { pick: { kind: "consent" }, box: notice };
  const logo = el.closest(".logo");
  if (logo) return { pick: { kind: "look" }, box: logo };
  const part = el.closest(".l-p, .l-form h2, .l-shot, .l-org, .l-foot");
  if (part) return { pick: { kind: "page" }, box: part };
  return { pick: { kind: "look" }, box: null };
}

/** The element of `pick` in the page, to outline it. The look and the parts of the page have none. */
export function partOf(doc: Document, pick: PagePick | null): Element | null {
  if (!pick) return null;
  if (pick.kind === "question") return doc.getElementById(`${QUESTION}${pick.key}`)?.closest(".f") ?? null;
  if (pick.kind === "words") return pick.part === "button" ? doc.getElementById("send") : doc.querySelector(pick.part === "headline" ? "h1" : ".intro");
  if (pick.kind === "consent") return doc.getElementById("notice");
  return null;
}

/** The pick that still has something to show. A question that is gone, or a page part of a plain form, shows the list. */
export function livePick(pick: PagePick | null, model: Pick<FormModel, "fields" | "landing">): PagePick | null {
  if (pick?.kind === "question" && !model.fields.some((f) => f.key === pick.key)) return null;
  if (pick?.kind === "page" && !model.landing) return null;
  return pick;
}

/** A press that moves further than this is a drag or a scroll. */
const DRAG = 8;

type PageEvents = {
  pick: (pick: PagePick) => void;
  /** The part under the pointer, or null. */
  over: (box: Element | null) => void;
  /** Escape inside the page. */
  escape: () => void;
};

/**
 * Listen to a page. It reads the point of the pointer, because a disabled button gives no click. Each default
 * act of the page stops: a link, a post, a list that opens, a box that ticks. The function that it returns
 * takes the listeners off.
 */
export function listenPage(doc: Document, on: PageEvents): () => void {
  let down: { x: number; y: number } | null = null;
  const at = (e: PointerEvent): Element | null =>
    // The bar that scrolls the page is no part of it.
    e.clientX >= doc.documentElement.clientWidth ? null : doc.elementFromPoint(e.clientX, e.clientY);
  const press = (e: Event) => {
    const p = e as PointerEvent;
    down = p.button === 0 && p.isPrimary ? { x: p.clientX, y: p.clientY } : null;
  };
  const lift = (e: Event) => {
    const p = e as PointerEvent;
    const from = down;
    down = null;
    if (!from || Math.hypot(p.clientX - from.x, p.clientY - from.y) > DRAG) return;
    const found = pickOf(at(p));
    if (found) on.pick(found.pick);
  };
  const move = (e: Event) => {
    const p = e as PointerEvent;
    on.over(p.pointerType === "mouse" ? (pickOf(at(p))?.box ?? null) : null);
  };
  const out = (e: Event) => {
    if (!(e as PointerEvent).relatedTarget) on.over(null);
  };
  const key = (e: Event) => {
    if ((e as KeyboardEvent).key === "Escape") on.escape();
  };
  const stop = (e: Event) => e.preventDefault();
  const all: [string, (e: Event) => void][] = [
    ["pointerdown", press],
    ["pointerup", lift],
    ["pointermove", move],
    ["pointerout", out],
    ["keydown", key],
    ...["mousedown", "click", "auxclick", "submit", "dragstart"].map((name): [string, (e: Event) => void] => [name, stop]),
  ];
  for (const [name, fn] of all) doc.addEventListener(name, fn, { capture: true });
  return () => {
    for (const [name, fn] of all) doc.removeEventListener(name, fn, { capture: true });
  };
}
