"use client";

/**
 * useDealQuotes: the quotes of the deal on the screen (CRX 10g-2, task 7295).
 *
 * `RecordSheet` holds it, not the section, so a look at another tab of the deal, or a new
 * read of the deal, keeps the unsaved lines. So the guards are here too. A link, a reload, a
 * closed tab, a move to another record and a change of account each ask first.
 *
 * With *on* false it holds nothing and sends no request: off the flag, for a record of
 * another kind, and in a Mirror CRM.
 *
 * ⚠️ One failed read of the mode gives null too, and a focus of the window starts that read. So
 * an open quote, or a new one with no clear answer, stays while the same deal is on the screen.
 */

import { useEffect, useRef, useState, useSyncExternalStore } from "react";

import { useAccess } from "@/components/AccessProvider";
import { hasCapability } from "@/lib/access";
import { accountHasLeft } from "@/lib/accountLeave";
import { takeBackLeave } from "@/lib/accountQuestion";
import { useLeaveGuard } from "@/lib/studio/useLeaveGuard";
import { useCachedResource } from "@/lib/useCachedResource";

import { ADMIN_CAPABILITY } from "./connect";
import { holdQuote, releaseQuote } from "./quoteGuard";
import { bindPresses } from "./quoteNext";
import { listQuotes, type QuoteRow } from "./quotes";
import { createQuoteStore, isDirty, type QuoteFormState, type QuoteStore } from "./quoteStore";

export type DealQuotes = {
  store: QuoteStore;
  state: QuoteFormState;
  dirty: boolean;
  /** An admin of the CRM. The gateway checks it again at each save. */
  admin: boolean;
  /** Null while the first read runs. */
  rows: QuoteRow[] | null;
  /** The read failed, and there is nothing to show. */
  failed: boolean;
  refresh: () => void;
};

/** The member works in a quote, or a press waits for its answer. */
const inUse = (state: QuoteFormState) => state.openId !== null || state.opening !== null || state.making === "running" || state.making === "unsure";

export function useDealQuotes(recordId: string, on: boolean): DealQuotes | null {
  const { access } = useAccess();
  const make = (id: string | null) => ({ id, store: createQuoteStore(id ?? "") });
  const [held, setHeld] = useState(() => make(on ? recordId : null));
  const dealId = on || (held.id === recordId && inUse(held.store.get())) ? recordId : null;
  // `j` and `k` change the deal under the open sheet. The guard asked before that move.
  if (held.id !== dealId) setHeld(make(dealId));
  const list = useCachedResource<QuoteRow[]>(dealId ? `crm:quotes:${dealId}` : null, () => listQuotes(dealId!));
  const { store } = held;
  const { refresh } = list;
  useEffect(() => store.bind(access.email || null, refresh), [store, access.email, refresh]);
  const org = access.organization?.id ?? access.organization?.slug;
  useEffect(() => bindPresses(access.email, org), [access.email, org]);
  const state = useSyncExternalStore(store.subscribe, store.get, store.get);
  const dirty = isDirty(state);

  // It asks for a change of account too, through the one dialog (`lib/accountQuestion.ts`). After
  // "Leave" the browser asks nothing for `LEAVE_MS`, or until the page is gone once the account left.
  const neverSkip = useRef(false);
  useLeaveGuard(dirty, neverSkip);
  // What the member types after a "Leave" is new, so the question comes back before that time ends,
  // but not once the account left. The answer of a save changes `saved` too, and it brings nothing back.
  const before = useRef(state);
  useEffect(() => {
    const was = before.current;
    before.current = state;
    if (dirty && state.draft !== was.draft && state.saved === was.saved && !accountHasLeft()) takeBackLeave();
  }, [state, dirty]);
  useEffect(() => {
    if (!dirty || !dealId) return;
    holdQuote(dealId);
    return () => releaseQuote(dealId);
  }, [dirty, dealId]);

  if (!dealId) return null;
  return { store, state, dirty, admin: hasCapability(access, ADMIN_CAPABILITY), rows: list.data ?? null, failed: !list.data && list.error !== null, refresh };
}
