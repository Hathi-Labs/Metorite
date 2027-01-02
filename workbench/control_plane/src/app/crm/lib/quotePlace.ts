/**
 * The focus and the scroll place of the quote form (CRX 10g-2, task 7295).
 *
 * ⚠️ THE RULE. An answer comes late, and the member can type in another field by then. So an answer
 * moves neither the focus nor the view, unless the focus still waits: on Save, on the mark beside
 * it, or on nothing (the page, or a box around the target). A moved focus sends the next digit into
 * the wrong field, and a save then writes it.
 *

 * The same rule holds for a quote that opens in the place of the Overview (`openGate`).
 *
 * Each move of the form goes through this file. Fence: the source test in
 * `components/recordQuotes.live.test.tsx`, which finds a `.focus(` or a scroll in the other files.
 */

import { RECORD_PAGE_ATTR } from "./recordNav";

/** The row of Save and its mark. A focus in it waits for the answer. */
const HOME = "[data-quote-home]";
/** The mark beside Save. After a press of Save, the focus waits there. */
const MARK = "[data-save-mark]";
/** A control that the member works in. */
const FIELD = 'input, textarea, select, [role="combobox"], [aria-haspopup]';

/** May an answer move the focus to *target*? *from* is the control that the member just pressed for it. */
export function mayMove(target: Element, from: Element | null = null): boolean {
  const on = document.activeElement;
  return on === null || on === from || on === target || on.contains(target) || on.closest(HOME) !== null;
}

/** The late refusal of a save: it moves the member only from the mark or from the page itself. A member
 * on Download, or on any other control of that row, went on to something else. */
function waits(target: Element, from: Element | null = null): boolean {
  const on = document.activeElement;
  return on === null || on === document.body || on === from || on === target || on.closest(MARK) !== null;
}

/** An open edit of the card. Its text goes away when a quote takes the place of the Overview. */
const EDITORS = "input, textarea, [data-crm-editing]";
const TICKS = ["checkbox", "radio", "hidden"];

/** Why a quote does not open now. `form`: the card has an open edit. `away`: the member is somewhere else. */
export type Gate = () => "open" | "form" | "away";

/**
 * Ask it as the member presses a control of *list*, the quotes on the Overview, and call the result
 * when the answer is there. Another tab and another deal take the list off the page.
 */
export function openGate(list: Element | null, opener: Element | null = null): Gate {
  // *opener*: the press was in a dialog, which gives the focus back to this control.
  const from = opener ?? document.activeElement;
  return () => {
    if (!list?.isConnected) return "away";
    const card = list.closest(`[${RECORD_PAGE_ATTR}]`);
    const edits = [...(card?.querySelectorAll<HTMLInputElement>(EDITORS) ?? [])];
    if (edits.some((e) => !list.contains(e) && !TICKS.includes(e.type))) return "form";
    return mayMove(list, from) ? "open" : "away";
  };
}

/** Move the focus after an answer, by the rule. `stay` keeps the view. `late`: the refusal of a save. False: nothing moved. */
export function moveFocus(target: HTMLElement | null | undefined, how: { from?: Element | null; stay?: boolean; late?: boolean } = {}): boolean {
  if (!target || !(how.late ? waits : mayMove)(target, how.from)) return false;
  target.focus({ preventScroll: how.stay ?? false });
  return true;
}

/** Bring *target* into view after the refusal of a save, by the same rule. False: nothing moved. */
export function moveView(target: HTMLElement | null | undefined): boolean {
  if (!target || !waits(target)) return false;
  target.scrollIntoView({ block: "nearest" });
  return true;
}

/** The member asked to go there. So the rule does not count. */
export function goTo(target: HTMLElement | null | undefined): void {
  target?.focus();
  target?.scrollIntoView({ block: "nearest" });
}

/** The element that scrolls *el*. In a low window that is the page of the record, not the form. */
function scroller(el: Element): HTMLElement | null {
  for (let at: Element | null = el; at; at = at.parentElement) {
    if (/auto|scroll/.test(getComputedStyle(at).overflowY)) return at as HTMLElement;
  }
  return null;
}

/** The lowest visible line of *view*, above the Ask bar (`askBarClearance.ts`). */
const floor = (view: HTMLElement) =>
  view.getBoundingClientRect().bottom - (parseFloat(getComputedStyle(view).getPropertyValue("--askbar-extra")) || 0);

/** The whole of *el* shows. */
export function inView(el: Element): boolean {
  const view = scroller(el);
  const { top, bottom } = el.getBoundingClientRect();
  return view ? top >= view.getBoundingClientRect().top - 1 && bottom <= floor(view) + 1 : bottom <= window.innerHeight + 1;
}

/**
 * The control of *form* that *el* belongs to. An open list draws at the end of the page, not in the
 * form, so its button stands for it. Null: *el* is somewhere else.
 */
export function partOf(form: Element, el: Element | null): Element | null {
  if (!el || form.contains(el)) return el;
  const list = el.getAttribute("aria-controls") ?? el.closest('[role="listbox"]')?.getAttribute("id");
  return [...form.querySelectorAll("[aria-controls]")].find((e) => e.getAttribute("aria-controls") === list) ?? null;
}

/** Where the field that the member works in stands now. `keepField` puts it back there after the draw. */
export type Field = { el: Element; on: Element | null; top: number };

export function fieldNow(form: Element): Field | null {
  const on = document.activeElement;
  const el = partOf(form, on);
  return el && el.closest(FIELD) === el ? { el, on, top: el.getBoundingClientRect().top } : null;
}

/** An answer can add words over the field, or give the form another scroller. The field stays in its place. */
export function keepField({ el, on, top }: Field): void {
  if (document.activeElement !== on) return;
  const view = scroller(el);
  if (!view) return;
  view.scrollTop += el.getBoundingClientRect().top - top;
  const under = el.getBoundingClientRect().bottom + 4 - floor(view);
  if (under > 0) view.scrollTop += under;
}

/** A part of the form that the member can come back to: a line, or a field by its id. */
export type Place = { line: string | null; id: string | null; key: string | null; top: number | null };

function named(el: Element, top: number | null): Place {
  const line = el.closest("[data-line]");
  return {
    line: line?.getAttribute("data-line-id") ?? null,
    key: line?.getAttribute("data-line") ?? null,
    id: line ? null : el.getAttribute("id"),
    top,
  };
}

/**
 * Where the member is in *form*: the first part on the screen. In a low window the member had to
 * scroll to the save bar at the foot, so there it is the part that they worked in last.
 */
export function placeNow(form: HTMLElement, last: Element | null): Place | null {
  if (scroller(form) !== form) return last ? named(last, null) : null;
  const { top } = form.getBoundingClientRect();
  const first = form.querySelectorAll("[data-line], input[id], textarea[id]");
  const el = [...first].find((e) => e.getBoundingClientRect().bottom > top + 8);
  return el ? named(el, el.getBoundingClientRect().top - top) : null;
}

/** Go back to *place*. It gives the part, or null when the quote does not have it now. */
export function backTo(form: HTMLElement, place: Place | null): HTMLElement | null {
  if (!place) return null;
  const line = (name: string, value: string | null) => (value ? form.querySelector<HTMLElement>(`[${name}="${value}"]`) : null);
  const el = line("data-line-id", place.line) ?? line("data-line", place.key) ?? line("id", place.id);
  const view = el && scroller(el);
  if (!el || !view) return el;
  const [box, own] = [view.getBoundingClientRect(), el.getBoundingClientRect()];
  view.scrollTop += own.top - box.top - (place.top ?? Math.max(0, (box.height - own.height) / 2));
  return el;
}

/** The focus on a part that is no control, such as a line. It is no stop of the Tab key. */
export function focusPart(el: HTMLElement): boolean {
  const part = el.closest<HTMLElement>("[data-line]") ?? el.parentElement ?? el;
  if (!mayMove(part)) return false;
  part.setAttribute("tabindex", "-1");
  part.addEventListener("blur", () => part.removeAttribute("tabindex"), { once: true });
  return moveFocus(part, { stay: true });
}
