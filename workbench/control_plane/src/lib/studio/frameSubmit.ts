/**
 * A form submit in the frame of a custom screen (task 6604, STU-EVAL-R5-F2).
 *
 * The frame of a screen is `sandbox="allow-scripts"` and nothing more (`components/SandboxedHtml.tsx`,
 * `lib/theme/sandbox-frame.ts`). With no `allow-forms`, the browser blocks a form submission BEFORE
 * the `submit` event, and logs "Blocked form submission". So a screen's own `<form onSubmit>` never
 * ran: round 5 of the Studio build eval pressed "Submit claim", "Add customer" and "Create ticket" in
 * two apps that Mira built, and nothing happened. `StudioForm` works round it by itself
 * (`kitFormPicker.ts`), and a screen of Mira did not.
 *
 * This file lets a screen's own form work, and keeps `allow-forms` off. The sandbox stays the seam
 * that holds tenant code: a real submission could move the frame to another address.
 *
 *  - A click on an EXPLICIT submit button of a form (a `<button type="submit">`, or an
 *    `<input type="submit|image">`), that the screen did not cancel itself, is cancelled, so the
 *    browser has nothing to block. The form's fields are checked (`reportValidity`, unless the form
 *    or the button says `novalidate`). Then a `submit` event goes to the form, with the button as
 *    its submitter. React's `onSubmit` hears it.
 *  - A `<button>` with NO type attribute does not count, although a browser treats it as a submit
 *    button. Kit parts draw buttons with no type (a Tabs segment, a calendar arrow, a table sort, a
 *    dialog close), and a screen can put them in its form: each of them would then submit the form
 *    (review of PR 4860). So the screen names its submit button: `<Button type="submit">`.
 *  - Enter in a one-line field of a form with NO button and only ONE such field does the same, as the
 *    browser's implicit submission does. With a button, the browser clicks the first one itself, and
 *    the first rule takes that click when it is an explicit submit button. With two or more fields,
 *    the browser submits nothing, and neither does this file.
 *  - The submit listeners are on `window`, in the bubble phase, so each handler of the screen runs first. A
 *    screen that calls `preventDefault` in its own click or key handler keeps that choice. One more click
 *    listener runs in the capture phase, first of all, and notes which control was a submit button when the
 *    click started (`createClickGate`, task 6671).
 *  - The `submit` event that this file sends has no default action, so the frame never navigates.
 *
 * The decisions are pure (`submitOfClick`, `submitOfEnter`), so the node vitest holds them. The real
 * proof needs a sandboxed frame in a browser: `e2e/studio-screen-form.spec.ts`.
 */

/** The parts of a control that the decisions read. A DOM element has them. */
export interface ControlLike {
  tagName: string;
  type?: string;
  disabled?: boolean;
  form?: FormLike | null;
  hasAttribute?(name: string): boolean;
  getAttribute?(name: string): string | null;
}

/** The parts of a form that the decisions read. */
export interface FormLike {
  noValidate?: boolean;
  querySelector?(selector: string): unknown;
  /** The controls of the form (`HTMLFormElement.elements`), also those that a `form=` attribute ties to it. */
  elements?: ArrayLike<ControlLike>;
}

/** The submit buttons of a form: what the browser's implicit submission would click. */
export const SUBMIT_BUTTONS = 'button:not([type]), button[type="submit"], input[type="submit"], input[type="image"]';

/** The one-line field types for which Enter submits a form. */
const ENTER_SUBMITS: ReadonlySet<string> = new Set([
  "text", "search", "url", "tel", "email", "password", "date", "month", "week", "time",
  "datetime-local", "number",
]);

/** True for a control that names itself a submit control: `<button type="submit">`, `<input type="submit|image">`. */
export function isSubmitControl(el: ControlLike | null | undefined): boolean {
  if (!el) return false;
  const tag = el.tagName.toUpperCase();
  if (tag === "BUTTON") {
    // The ATTRIBUTE, not the `type` property: a button with no type attribute reads "submit" there.
    const attr = el.getAttribute ? el.getAttribute("type") : null;
    return (attr ?? "").trim().toLowerCase() === "submit";
  }
  const type = (el.type ?? "").toLowerCase();
  if (tag === "INPUT") return type === "submit" || type === "image";
  return false;
}

/**
 * True when the browser's implicit submission has a button to click. `querySelector` sees only the buttons
 * INSIDE the form, so `elements` is read too: it holds a button that `form="<id>"` ties to the form from
 * outside (task 6677). An image input is in no `elements` list, so the selector stays for it.
 */
function hasSubmitButton(form: FormLike): boolean {
  if (form.querySelector?.(SUBMIT_BUTTONS)) return true;
  return Array.from(form.elements ?? []).some((c) =>
    isSubmitControl(c) || (c.tagName.toUpperCase() === "BUTTON" && !c.getAttribute?.("type")));
}

/** The fields of a form for which Enter submits: more than one, and the browser submits nothing. */
function enterFields(form: FormLike): number {
  const all = form.elements ? Array.from(form.elements) : [];
  return all.filter((c) => c.tagName.toUpperCase() === "INPUT" && ENTER_SUBMITS.has((c.type ?? "text").toLowerCase() || "text")).length;
}

export interface SubmitPlan {
  form: FormLike;
  /** Check the fields first (`reportValidity`). False for `novalidate` on the form or `formnovalidate` on the button. */
  validate: boolean;
}

/** What a click on `el` must do: null leaves the click to the browser and the screen. */
export function submitOfClick(el: ControlLike | null | undefined, defaultPrevented: boolean): SubmitPlan | null {
  if (defaultPrevented || !el || el.disabled || !isSubmitControl(el)) return null;
  const form = el.form ?? null;
  if (!form) return null;
  const skip = Boolean(form.noValidate) || Boolean(el.hasAttribute?.("formnovalidate"));
  return { form, validate: !skip };
}

export interface KeyLike {
  key: string;
  defaultPrevented: boolean;
  isComposing?: boolean;
  keyCode?: number;
  altKey?: boolean;
  ctrlKey?: boolean;
  metaKey?: boolean;
  shiftKey?: boolean;
}

/** What Enter in `el` must do: null when the browser clicks a submit button itself, or nothing submits. */
export function submitOfEnter(ev: KeyLike, el: ControlLike | null | undefined): SubmitPlan | null {
  if (ev.key !== "Enter" || ev.defaultPrevented || ev.isComposing || ev.keyCode === 229) return null;
  if (ev.altKey || ev.ctrlKey || ev.metaKey || ev.shiftKey) return null;
  if (!el || el.disabled || el.tagName.toUpperCase() !== "INPUT") return null;
  if (!ENTER_SUBMITS.has((el.type ?? "text").toLowerCase() || "text")) return null;
  const form = el.form ?? null;
  if (!form) return null;
  // With a button, the browser clicks it, and the click rule sends the submit when it is an explicit one.
  if (hasSubmitButton(form)) return null;
  // With two or more such fields and no button, the browser submits nothing (implicit submission).
  if (form.elements && enterFields(form) > 1) return null;
  return { form, validate: !form.noValidate };
}

/** Send the `submit` event of one plan. A form that fails its check shows why, and nothing is sent. */
function send(plan: SubmitPlan, submitter: Element | null, win: Window & typeof globalThis): void {
  const form = plan.form as HTMLFormElement;
  if (plan.validate && typeof form.reportValidity === "function" && !form.reportValidity()) return;
  const init = { bubbles: true, cancelable: true };
  const SubmitEv = (win as unknown as { SubmitEvent?: typeof SubmitEvent }).SubmitEvent;
  const ev = typeof SubmitEv === "function"
    ? new SubmitEv("submit", { ...init, submitter: submitter as HTMLElement | null })
    : new win.Event("submit", init);
  form.dispatchEvent(ev);
}

/**
 * The submit buttons of the clicks in flight, taken when each click STARTS (the capture phase on the window,
 * before any listener of the screen). Task 6671, round 5: Mira drew "Edit" (type="button") and, in its place, a
 * Save button (type="submit") once the editor opened. React reused the same <button>, so when the click reached
 * the window in the bubble phase it was a submit button in a form, and the shim saved the quote the member only
 * meant to open. A browser does the same with allow-forms (it reads the type after the listeners), but the shim
 * is the only submit path of the frame, so it keeps to what the member pressed: a control submits only when it is
 * a submit control both at the start of the click and when the click bubbles to the window.
 */
export function createClickGate(): { start: (el: ControlLike | null | undefined) => void; pressed: (el: ControlLike | null | undefined) => boolean } {
  const armed = new WeakSet<object>();
  return {
    start(el) {
      // Each click decides again: a click that never bubbled (the screen stopped it) leaves no stale arm.
      if (!el) return;
      if (isSubmitControl(el)) armed.add(el);
      else armed.delete(el);
    },
    pressed(el) {
      if (!el || !armed.has(el)) return false;
      armed.delete(el);
      return true;
    },
  };
}

const INSTALLED = "__ccFrameSubmit";

/**
 * Install the three listeners on the window of the frame, once. Returns a function that removes them
 * (for a test). A second call returns a no-op.
 */
export function installFrameSubmit(win: Window & typeof globalThis): () => void {
  const flags = win as unknown as Record<string, unknown>;
  if (flags[INSTALLED]) return () => undefined;
  flags[INSTALLED] = true;
  const gate = createClickGate();
  const controlOf = (e: Event) => {
    const target = e.target instanceof win.Element ? e.target : null;
    return target?.closest("button, input") as (HTMLButtonElement | HTMLInputElement) | null;
  };
  const onClickStart = (e: MouseEvent) => gate.start(controlOf(e));
  const onClick = (e: MouseEvent) => {
    const el = controlOf(e);
    // A control that became a submit button during this click (the screen swapped it) does not submit.
    if (!gate.pressed(el)) return;
    const plan = submitOfClick(el, e.defaultPrevented);
    if (!plan) return;
    e.preventDefault();
    send(plan, el, win);
  };
  const onKey = (e: KeyboardEvent) => {
    const el = e.target instanceof win.HTMLInputElement ? e.target : null;
    const plan = submitOfEnter(e, el);
    if (!plan) return;
    e.preventDefault();
    send(plan, null, win);
  };
  win.addEventListener("click", onClickStart, true);
  win.addEventListener("click", onClick);
  win.addEventListener("keydown", onKey);
  return () => {
    win.removeEventListener("click", onClickStart, true);
    win.removeEventListener("click", onClick);
    win.removeEventListener("keydown", onKey);
    flags[INSTALLED] = false;
  };
}
