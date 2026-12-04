/**
 * The Undo scope of the CRM (CRM-U17b-2a, `crm_platform.md` §20.21).
 *
 * `app/crm/page.tsx` claims ONE scope, and it follows the tab. Entering the
 * CRM clears the entries of another app. Leaving the settings tab changes the
 * scope string, so the settings entries clear and Ctrl+Z on a list never
 * rewrites a setting off screen (the invariant at the top of
 * `components/UndoProvider.tsx`). `UndoProvider` has no unmount effect, so the
 * claim lives at the CRM root, where it never unmounts inside the CRM.
 * No other CRM surface records an undo entry today. A surface that starts to
 * must use this scope or a longer one that starts with `crm:`.
 */

import { UNDO_FAILED } from "@/lib/useAction";
import { failureWords } from "@/lib/failureWords";

export const CRM_SETTINGS_SCOPE = "crm:settings";
export const CRM_SCOPE = "crm";

export function crmUndoScope(tab: string): string {
  return tab === "settings" ? CRM_SETTINGS_SCOPE : CRM_SCOPE;
}

/**
 * The words for an undo that failed after Ctrl+Z, or null when none failed.
 * `UndoProvider` holds the raw error, and `failureWords` cleans it.
 */
export function undoFailureWords(error: string | null | undefined): string | null {
  if (!error) return null;
  return failureWords(new Error(error), UNDO_FAILED);
}
