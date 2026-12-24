/**
 * The back row of the phone sheet (ONE-1d, task 5273, flag
 * `NEXT_PUBLIC_SHELL_SHEET_BACK`, default off).
 *
 * On a phone the full sheet covers the whole page. With the flag on, the
 * sheet shows "← <app name>" above its header. A tap drops the sheet to the
 * peek strip, so the member sees the app again. The dock wires the tap to
 * `toPeek`, the same drop as the sheet handle. The thread, the ask and the
 * draft stay, because the sheet does not close.
 *
 * The app name is `facts.app` when the page sets it: the Studio IDE gives the
 * name of the app it builds (`ideFacts`). Every other app shows the name of
 * its pane in the nav (`paneAt`), such as "Email" or "Tasks". The row never
 * shows `facts.label`, because that names the open record, not the app. A
 * page with no pane (My Day, a chat page) gets no back row.
 *
 * The row needs the strip, so it needs the chat-first flag too
 * (`chat_first_surface.md` §4.1). A desktop never draws it: its side panel
 * does not cover the page.
 *
 * Fence (R7): `sheetBack.test.tsx`.
 */

import type { NavPane } from "@/lib/nav";
import type { AssistantFacts, AssistantMode } from "./assistant";

const fold = (v: string | undefined): string => (v ?? "").replace(/\s+/g, " ").trim();

/** The app name the back row shows, or null when the sheet shows no back row. */
export function sheetBackLabel(a: {
  on: boolean;
  open: boolean;
  phone: boolean;
  chatFirst: boolean;
  form: AssistantMode;
  here: Pick<NavPane, "label"> | null;
  facts: AssistantFacts | null;
}): string | null {
  if (!a.on || !a.open || !a.phone || !a.chatFirst || a.form !== "full") return null;
  if (!a.here) return null;
  const name = fold(a.facts?.app) || fold(a.here.label);
  return name ? name : null;
}

