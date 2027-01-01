"use client";

/**
 * useDocumentDetails: the one store of the "Company details" tab (OI-6a).
 *
 * The page holds it, not the tab, so a look at another tab keeps what the admin
 * typed. So the leave guard is here too: a reload or a link asks first on each
 * tab, for as long as the form holds an unsaved edit. ⚠️ It does not look at the
 * right: when the session ends, the page hides the form, and the text is still at
 * risk. It reads once, for a holder of `admin:settings:manage` only, and not before
 * the page knows its organization. A read that filled no form runs again when the page
 * shows another organization. The tab draws only when `shown` is true
 * (`documentDetails.ts`, rule 1).
 */

import { useEffect, useRef, useState, useSyncExternalStore } from "react";

import { useLeaveGuard } from "@/lib/studio/useLeaveGuard";
import { createDetailsStore, isDirty, type DetailsState, type DetailsStore } from "./documentDetails";

/** The right that the gateway asks for (`routes/document_details.py`). */
export const DETAILS_CAPABILITY = "admin:settings:manage";

export interface DocumentDetails {
  store: DetailsStore;
  state: DetailsState;
  /** The tab draws: the form is ready, or its read failed after the gates. */
  shown: boolean;
  /** True while the read is in flight, so a `?tab=company-details` link waits. */
  pending: boolean;
}

export function useDocumentDetails(enabled: boolean, organization: string | null): DocumentDetails {
  const page = useRef<string | null>(null);
  const busy = useRef(false);
  const [store] = useState(() => createDetailsStore(() => page.current));
  const state = useSyncExternalStore(store.subscribe, store.get, store.get);
  useEffect(() => {
    page.current = organization;
    if (!enabled || organization === null || busy.current) return;
    const first = async () => {
      busy.current = true;
      let asked: string | null;
      do {
        // Only the first read. A later one would replace what the admin typed.
        if (store.get().saved !== null) break;
        asked = page.current;
        await store.load();
        // The page can show another organization now, and that answer drew no form.
      } while (page.current !== null && page.current !== asked);
      busy.current = false;
    };
    void first();
  }, [enabled, organization, store]);
  const neverSkip = useRef(false);
  useLeaveGuard(isDirty(state), neverSkip);
  return {
    store,
    state,
    shown: enabled && (state.phase === "ready" || state.phase === "failed"),
    pending: enabled && organization !== null && state.phase === "checking",
  };
}
