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
 *  - A click on a submit button of a form (a `<button>` of type submit, which is the default, or an
 *    `<input type="submit|image">`), that the screen did not cancel itself, is cancelled, so the
 *    browser has nothing to block. The form's fields are checked (`reportValidity`, unless the form
 *    or the button says `novalidate`). Then a `submit` event goes to the form, with the button as
 *    its submitter. React's `onSubmit` hears it.
 *  - Enter in a one-line field of a form with NO submit button does the same. With a submit button,
 *    the browser's own implicit submission clicks it, and the first rule takes that click.
 *  - The listeners are on `window`, in the bubble phase, so each handler of the screen runs first. A
 *    screen that calls `preventDefault` in its own click or key handler keeps that choice.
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
}

/** The parts of a form that the decisions read. */
export interface FormLike {
  noValidate?: boolean;
  querySelector?(selector: string): unknown;
}

/** The submit buttons of a form: what the browser's implicit submission would click. */
export const SUBMIT_BUTTONS = 'button:not([type]), button[type="submit"], input[type="submit"], input[type="image"]';

/** The one-line field types for which Enter submits a form. */
const ENTER_SUBMITS: ReadonlySet<string> = new Set([
  "text", "search", "url", "tel", "email", "password", "date", "month", "week", "time",
  "datetime-local", "number",
]);

/** True for a control that submits its form on a click. */
export function isSubmitControl(el: ControlLike | null | undefined): boolean {
  if (!el) return false;
  const tag = el.tagName.toUpperCase();
  const type = (el.type ?? "").toLowerCase();
  if (tag === "BUTTON") return type === "" || type === "submit";
  if (tag === "INPUT") return type === "submit" || type === "image";
  return false;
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
  // With a submit button, the browser clicks it, and the click rule sends the submit.
  if (form.querySelector?.(SUBMIT_BUTTONS)) return null;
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

const INSTALLED = "__ccFrameSubmit";

/**
 * Install the two listeners on the window of the frame, once. Returns a function that removes them
 * (for a test). A second call returns a no-op.
 */
export function installFrameSubmit(win: Window & typeof globalThis): () => void {
  const flags = win as unknown as Record<string, unknown>;
  if (flags[INSTALLED]) return () => undefined;
  flags[INSTALLED] = true;
  const onClick = (e: MouseEvent) => {
    const target = e.target instanceof win.Element ? e.target : null;
    const el = target?.closest("button, input") as (HTMLButtonElement | HTMLInputElement) | null;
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
  win.addEventListener("click", onClick);
  win.addEventListener("keydown", onKey);
  return () => {
    win.removeEventListener("click", onClick);
    win.removeEventListener("keydown", onKey);
    flags[INSTALLED] = false;
  };
}
