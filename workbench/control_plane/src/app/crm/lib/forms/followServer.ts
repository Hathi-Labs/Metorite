// ── The open editor follows the saved form (CRM-M10 WF-6a, task 5905) ───────
//
// The chat changes a form while its editor is open. The section reads the form
// again, and this module decides what the editor does with the read. Edits that
// are not saved are never lost: the member chooses. The version of the form
// tells a newer read from an old one, so a read with no news does nothing.

import { shownForm } from "./drafts";
import { isDirty, modelOf, type FormModel } from "./editorState";
import type { Form } from "./types";

/** What the editor of one form holds: the saved form, its model, and the model on screen. */
export type Held = { saved: Form | null; baseline: FormModel; model: FormModel };

/**
 * `none`: the read is no news. `take`: nothing on screen is unsaved, so show the read.
 * `keep`: only the status changed, so keep the edits and take the status.
 * `ask`: the read and the member changed the form, so the member chooses.
 */
export type Follow = "none" | "take" | "keep" | "ask";

export function followRead(held: Held, read: Form | null, drafts = true): Follow {
  if (!read || !held.saved || read.id !== held.saved.id || read.version <= held.saved.version) return "none";
  const next = modelOf(shownForm(read, drafts));
  if (!isDirty(held.model, held.baseline) || !isDirty(held.model, next)) return "take";
  return isDirty(next, held.baseline) ? "ask" : "keep";
}

/** Show the read. No edit stays. */
export function takeRead(read: Form, drafts = true): Held {
  const model = modelOf(shownForm(read, drafts));
  return { saved: read, baseline: model, model };
}

/**
 * The answer of a save, a status change or a mail approval that came after the member kept typing.
 * `started` is the model when the call began, `now` is the model on screen when the answer came.
 * A key that the member did not touch takes the server's value. A key that they touched keeps theirs,
 * so it stays unsaved. The saved form and its version are the answer's, so the next save goes through.
 */
export function landAnswer(started: FormModel, now: FormModel, answer: Form, drafts = true): Held {
  const server = modelOf(shownForm(answer, drafts));
  const model = { ...server } as Record<string, unknown>;
  for (const key of Object.keys(now) as (keyof FormModel)[]) {
    if (JSON.stringify(started[key]) !== JSON.stringify(now[key])) model[key] = now[key];
  }
  return { saved: answer, baseline: server, model: model as FormModel };
}

/** Keep the edits over the read. The next save sends the version of the read, so it goes through. */
export function keepEdits(held: Held, read: Form, drafts = true): Held {
  return { saved: read, baseline: modelOf(shownForm(read, drafts)), model: held.model };
}

type Detail = { id: string; form: Form | null; error: string | null };

/** The form that the section holds after a read. A read that came late never replaces a newer one. */
export function newerDetail(held: Detail | null, read: Form): Detail {
  return held?.id === read.id && held.form && held.form.version >= read.version ? held : { id: read.id, form: read, error: null };
}

/**
 * The side of a narrow pane that a newly opened editor starts on. A form that the chat made or opened
 * starts on the Preview, because the member watches it change. A form that the member opened starts on
 * the Settings. The editor reads this once, when it mounts, so a later change never moves a member who types.
 */
export function startSide(chatOpened: string | null, formId: string | null): "settings" | "preview" {
  return chatOpened !== null && chatOpened === formId ? "preview" : "settings";
}

// ── A form that the chat made ───────────────────────────────────────────────

/** The browser handler that `crm_create_form` calls (`agent-crm/agents.py`, `_show_form_in_page`). */
export const OPEN_FORM_TOOL = "crm.open_form";

const FORM_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** The form to open for a call of the chat, or why the page stays. Unsaved edits keep the page. */
export function openFormPlan(
  args: Record<string, unknown>,
  page: { on: boolean; openId: string | null; dirty: boolean },
): { open: string } | { stay: string } {
  const id = String(args.form_id ?? "");
  if (!page.on) return { stay: "not available" };
  if (!FORM_ID.test(id)) return { stay: "not a form id" };
  if (id === page.openId) return { stay: "open already" };
  if (page.dirty) return { stay: "the member has edits that are not saved" };
  return { open: id };
}
