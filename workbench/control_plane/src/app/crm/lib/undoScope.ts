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
 * root, where it never unmounts inside the CRM.
 *
 * **Leaving the CRM.** A page that claims no scope keeps the stack of the last
 * page. So the CRM root calls `leaveCrm` when it unmounts. It moves the stack to
 * `crm:left`, which empties it. Under React strict mode the effects run, clean
 * up and run again on mount, and the second run claims the real scope again.
 *
 * **A write that is still running.** `useAction` records the entry when the
 * write lands, and the member can be somewhere else by then. `keepInScope`
 * notes the claim when the write starts. When the claim changed, it records
 * nothing.
 * No other CRM surface records an undo entry today. A surface that starts to
 * must use this scope or a longer one that starts with `crm:`.
 */

import { UNDO_FAILED, type ActionSpec } from "@/lib/useAction";
import { failureWords } from "@/lib/failureWords";

export const CRM_SETTINGS_SCOPE = "crm:settings";
export const CRM_SCOPE = "crm";

/** `section` is the section that the page draws, never the raw URL value. */
export function crmUndoScope(tab: string, section: string): string {
  return tab === "settings" ? `${CRM_SETTINGS_SCOPE}:${section}` : CRM_SCOPE;
}

/** The scope after the CRM closes. No surface records into it. */
export const CRM_LEFT_SCOPE = "crm:left";

/** The scope that the CRM claims now, or null outside the CRM. */
let claimed: string | null = null;

export function claimCrmScope(scope: string): void {
  claimed = scope;
}

/** The CRM root unmounts: no CRM entry may run on the next page. */
export function leaveCrm(setScope: (scope: string) => void): void {
  claimed = null;
  setScope(CRM_LEFT_SCOPE);
}

/** Call it when the write starts. A write that lands in another scope records no Undo. */
export function keepInScope<T>(spec: ActionSpec<T>): ActionSpec<T> {
  const at = claimed;
  const { undo } = spec;
  if (!undo) return spec;
  return {
    ...spec,
    undo: (result) => (claimed !== at ? null : typeof undo === "function" ? undo(result) : undo),
  };
}

/**
 * The words for an undo that failed after Ctrl+Z, or null when none failed.
 * `UndoProvider` holds the raw error, and `failureWords` cleans it.
 */
export function undoFailureWords(error: string | null | undefined): string | null {
  if (!error) return null;
  return failureWords(new Error(error), UNDO_FAILED);
}
