// ── Click the page (CRM-M10 WF-3b, task 6090) ──────────────────────────────
//
// The editor shows the page of the server in a frame. A member clicks a part of that page, and the
// editor shows the settings of that part only. This file holds the rules, with no React.
//
// Security. The frame gets `allow-same-origin` and NOTHING else, so the app can read which element is
// under the pointer. With no `allow-scripts`, no script and no inline handler of the page runs, and the
// CSP tag of the page stays. The app reads ids and class names only. It writes the scroll place and the open
// state of a question into the page, and nothing else. A text of the form never becomes HTML of the app.
// Never add `allow-scripts` here: with `allow-same-origin` it would give the page the whole app.

import type { FormModel } from "./editorState";

/** The one right of the frame in the editor. Fences: `pagePick.test.ts`, `forms.test.tsx`, `e2e/crm-form-pick.spec.ts`. */
export const PICK_SANDBOX = "allow-same-origin";

/** The words of the page that are not a question. */
export type WordsPart = "headline" | "intro" | "button";

export type PagePick =
  | { kind: "question"; key: string }
  | { kind: "words"; part: WordsPart }
  | { kind: "look"; on?: "logo" }
  /** `part` is the place in the page, for the outline only. */
  | { kind: "page"; part?: number }
  | { kind: "consent" };

/** What a click on the page found: the settings to open, and the element to outline. */
export type Found = { pick: PagePick; box: Element | null; details?: HTMLDetailsElement };

const QUESTION = "f_";
/** The parts of a landing page. */
const PARTS = ".l-p, .l-form h2, .l-shot, .l-org, .l-foot";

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
  if (logo) return { pick: { kind: "look", on: "logo" }, box: logo };
  const part = el.closest(PARTS);
  if (part) {
    const place = [...el.ownerDocument.querySelectorAll(PARTS)].indexOf(part);
    const details = el.closest("summary")?.closest("details") ?? undefined;
    return { pick: { kind: "page", part: place }, box: part, details };
  }
  const shot = el.closest(".shot");
  return { pick: { kind: "look" }, box: shot };
}

/** The element of `pick` in the page, to outline it. */
export function partOf(doc: Document, pick: PagePick | null): Element | null {
  if (!pick) return null;
  if (pick.kind === "question") return doc.getElementById(`${QUESTION}${pick.key}`)?.closest(".f") ?? null;
  if (pick.kind === "words") return pick.part === "button" ? doc.getElementById("send") : doc.querySelector(pick.part === "headline" ? "h1" : ".intro");
  if (pick.kind === "consent") return doc.getElementById("notice");
  if (pick.kind === "look") return pick.on === "logo" ? doc.querySelector(".logo") : doc.documentElement;
  return doc.querySelectorAll(PARTS)[pick.part ?? -1] ?? null;
}

/** What is at a point of the page, in its own pixels. */
export const pickAt = (doc: Document, x: number, y: number): Found | null => pickOf(doc.elementFromPoint(x, y));

/** The pick that still has something to show. A question that is gone shows the list.
 * The Page card stays after "Make it a plain form", because it holds the Undo of that. */
export function livePick(pick: PagePick | null, model: Pick<FormModel, "fields">): PagePick | null {
  if (pick?.kind === "question" && !model.fields.some((f) => f.key === pick.key)) return null;
  return pick;
}
