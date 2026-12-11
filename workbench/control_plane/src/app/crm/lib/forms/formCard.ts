// CRM-M10 WF-6b (task 5906): the form in the chat. The template `formPreview` holds the form id and nothing
// else, so the card never carries a token or an answer of a visitor. These are its pure decisions: the id,
// the link, the state after a read, and the one store that tells the card that the Forms tab shows its form.

import { useSyncExternalStore } from "react";

import { DEFAULT_VIEW, openForm, viewHref } from "../urlState";

const FORM_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** The id of the card, or null when the data holds no form id. Any other key of the data is ignored. */
export function formCardId(data: unknown): string | null {
  const id = data && typeof data === "object" ? (data as Record<string, unknown>).form_id : null;
  return typeof id === "string" && FORM_ID.test(id) ? id : null;
}

/** The address that Open follows: the Forms tab, on this form. */
export function formCardHref(id: string): string {
  return viewHref(openForm(DEFAULT_VIEW, id));
}

export const FORM_CARD_GONE = "This form is not here.";
export const FORM_CARD_NO_ACCESS = "You do not have access to this form.";
export const FORM_CARD_FAILED = "The form did not load.";
export const FORM_CARD_LOADING = "Loading the form";

/** True when a second read may work: a gateway restart or a lost network, and not a 401, 403 or 404. */
export const formCardRetry = (status: number): boolean => ![401, 403, 404].includes(status);

/** What the card says for a read of the page that did not give a page. */
export function formCardWords(status: number): string {
  if (status === 404) return FORM_CARD_GONE;
  if (status === 401 || status === 403) return FORM_CARD_NO_ACCESS;
  return FORM_CARD_FAILED;
}

// ── The form that the Forms tab shows ───────────────────────────────────────

let shown: string | null = null;
const listeners = new Set<() => void>();

/** The Forms tab calls this with the form that it shows, and with null when it shows none. */
export function setShownForm(id: string | null): void {
  if (id === shown) return;
  shown = id;
  listeners.forEach((l) => l());
}

/** The form that the Forms tab shows now, as the store holds it. */
export const shownForm = (): string | null => shown;

/** Call `l` at each change of the shown form. The function that it returns stops the calls. */
export function watchShownForm(l: () => void): () => void {
  listeners.add(l);
  return () => void listeners.delete(l);
}

/** The title of a preview page, or "Web form" when it has none. It reads text and runs nothing. */
export function formCardTitle(html: string): string {
  try {
    const title = new DOMParser().parseFromString(html, "text/html").title.replace(/\s+/g, " ").trim();
    return title ? title.slice(0, 80) : "Web form";
  } catch {
    return "Web form";
  }
}

/** The form that the Forms tab shows now. A card for it draws nothing, so the form shows once. */
export function useShownForm(): string | null {
  return useSyncExternalStore(
    watchShownForm,
    shownForm,
    () => null,
  );
}
