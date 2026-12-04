/**
 * The Undo scope of the CRM (CRM-U17b-2a, `crm_platform.md` §20.21).
 *
 * `app/crm/page.tsx` claims ONE scope. On the settings tab it names the
 * section that the page DRAWS (`shownSection`), as `crm:settings:<section>`.
 * On every other tab it is `crm`. A settings URL with no section and the same
 * section by name then give one scope. A change of section or tab changes the
 * string, so the entries clear. Ctrl+Z never rewrites a card off screen (the
 * invariant at the top of `components/UndoProvider.tsx`). One section draws at
 * a time. `UndoProvider` has no unmount effect, so the claim lives at the CRM
 * root, where it never unmounts inside the CRM. A page outside the CRM that
 * claims no scope keeps the last stack.
 * No other CRM surface records an undo entry today. A surface that starts to
 * must use this scope or a longer one that starts with `crm:`.
 */

import { UNDO_FAILED } from "@/lib/useAction";
import { failureWords } from "@/lib/failureWords";

export const CRM_SETTINGS_SCOPE = "crm:settings";
export const CRM_SCOPE = "crm";

/** `section` is the section that the page draws, never the raw URL value. */
export function crmUndoScope(tab: string, section: string): string {
  return tab === "settings" ? `${CRM_SETTINGS_SCOPE}:${section}` : CRM_SCOPE;
}

/**
 * The words for an undo that failed after Ctrl+Z, or null when none failed.
 * `UndoProvider` holds the raw error, and `failureWords` cleans it.
 */
export function undoFailureWords(error: string | null | undefined): string | null {
  if (!error) return null;
  return failureWords(new Error(error), UNDO_FAILED);
}
