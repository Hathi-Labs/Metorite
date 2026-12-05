// ── A permission refusal that reads the access again (task 5189) ───────────
//
// An admin can change a grant while the console is open. A 403 of a
// permission check then reaches the caller as `api.grantChanged()`. The hook
// below is the one place that reads the member's access and the cached lists
// again. Only a path that calls it shows `GRANT_CHANGED`, the words that
// promise the page update. Every other path shows `GRANT_REFUSED`.
//
// Fence: `components/grantRefusal.test.ts`.

import { useAccess } from "@/components/AccessProvider";
import { invalidate } from "@/lib/dataCache";

import * as api from "./api";
import { GRANT_CHANGED } from "./connections";

/** The prefix of every cached read of this console (`invalidateConnections`). */
const CONSOLE_KEYS = "integrations:";

/**
 * A function that takes a caught error. For a permission refusal it reads the
 * access and the lists again, and gives `GRANT_CHANGED`. For any other error
 * it gives `null`, and the caller shows its own words.
 */
export function useGrantRefusal(): (err: unknown) => string | null {
  const { refresh } = useAccess();
  return (err: unknown) => {
    if (!api.isGrantChange(err)) return null;
    void refresh();
    invalidate(CONSOLE_KEYS);
    return GRANT_CHANGED;
  };
}
