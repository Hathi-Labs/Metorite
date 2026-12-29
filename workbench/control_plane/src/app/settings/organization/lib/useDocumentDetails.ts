"use client";

/**
 * useDocumentDetails: the one store of the "Company details" tab (OI-6a).
 *
 * The page holds it, not the tab, so a look at another tab keeps what the admin
 * typed. It reads once, for a holder of `admin:settings:manage` only. The tab
 * draws only when `shown` is true (`documentDetails.ts`, rule 1).
 */

import { useEffect, useState, useSyncExternalStore } from "react";

import { createDetailsStore, type DetailsState, type DetailsStore } from "./documentDetails";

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

export function useDocumentDetails(enabled: boolean): DocumentDetails {
  const [store] = useState(() => createDetailsStore());
  const state = useSyncExternalStore(store.subscribe, store.get, store.get);
  useEffect(() => {
    // Only the first read. A later one would replace what the admin typed.
    if (enabled && store.get().phase === "checking") void store.load();
  }, [enabled, store]);
  return {
    store,
    state,
    shown: enabled && (state.phase === "ready" || state.phase === "failed"),
    pending: enabled && state.phase === "checking",
  };
}
