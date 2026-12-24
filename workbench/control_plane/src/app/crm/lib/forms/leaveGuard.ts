// The editor tells the page that it holds edits that are not saved. The page asks
// before a click on a rail row leaves the forms, and the browser asks before
// the tab closes (`beforeunload`, set by the editor).

let dirty = false;

export function setFormsDirty(next: boolean): void {
  dirty = next;
}

export function formsDirty(): boolean {
  return dirty;
}

/**
 * A late answer may open the form `id`: the list of forms is on screen, or that same form. A member who went to
 * Leads, or who has another form open, is never pulled away.
 */
export function mayOpenLate(view: { tab: string; form?: string | null }, id: string): boolean {
  return view.tab === "forms" && (!view.form || view.form === id);
}

export const LEAVE_WORDS = "You have changes that are not saved. Leave and lose them?";

/** Ask once, only when there is something to lose. */
export function mayLeaveForms(ask: (words: string) => boolean): boolean {
  return !dirty || ask(LEAVE_WORDS);
}
