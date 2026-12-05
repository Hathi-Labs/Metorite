/**
 * The back row of the phone sheet (ONE-1d, task 5273, flag
 * `NEXT_PUBLIC_SHELL_SHEET_BACK`, default off).
 *
 * On a phone the full sheet covers the whole page. With the flag on, the
 * sheet shows "← <page name>" above its header. A tap drops the sheet to the
 * peek strip, so the member sees the page again. The thread, the ask and the
 * draft stay, because the sheet does not close.
 *
 * The page name is the `label` of the newest published facts
 * (`useAssistantFacts`). The Studio IDE publishes the app's name there
 * (`ideFacts`). A page with no label gets no back row.
 *
 * The row needs the strip, so it needs the chat-first flag too
 * (`chat_first_surface.md` §4.1). A desktop never draws it: its side panel
 * does not cover the page.
 *
 * Fence (R7): `sheetBack.test.ts`.
 */

import { setAssistantMode, type AssistantFacts, type AssistantMode } from "./assistant";

/** The page name the back row shows, or null when the sheet shows no back row. */
export function sheetBackLabel(a: {
  on: boolean;
  open: boolean;
  phone: boolean;
  chatFirst: boolean;
  form: AssistantMode;
  facts: AssistantFacts | null;
}): string | null {
  if (!a.on || !a.open || !a.phone || !a.chatFirst || a.form !== "full") return null;
  const name = a.facts?.label?.replace(/\s+/g, " ").trim();
  return name ? name : null;
}

/**
 * The tap on the back row: the sheet drops to the strip. It never closes the
 * assistant, so a live run, the ask and the draft stay.
 */
export function sheetBackTap(setMode: (mode: AssistantMode) => void = setAssistantMode): void {
  setMode("peek");
}
