"use client";

/**
 * The end lines of the runs of the rules over older mail (WS-17 EM-S11,
 * §14.4.6b). `sortRunWatcher` in `lib/sortRun.ts` decides. This hook feeds it
 * the mailbox list of the page.
 */

import { useCallback, useEffect, useState } from "react";

import { getProcessPastStatus } from "../lib/api";
import { type SortEnd, sortRunWatcher } from "../lib/sortRun";
import type { EmailAccount } from "../lib/types";

export function useSortRuns(accounts: ReadonlyArray<EmailAccount>, reread: () => unknown) {
  const [ends, setEnds] = useState<ReadonlyMap<string, SortEnd>>(() => new Map());
  // The list that the store held when the page mounted. It can be from an
  // earlier visit, so a run that it names is no proof that the member saw it.
  const [atMount] = useState(() => accounts);
  const [watcher] = useState(() =>
    sortRunWatcher({
      status: getProcessPastStatus,
      reread: () => void reread(),
      emit: setEnds,
    }),
  );
  useEffect(() => {
    if (accounts !== atMount) watcher.observe(accounts);
  }, [accounts, atMount, watcher]);
  const dismiss = useCallback((id: string) => watcher.dismiss(id), [watcher]);
  return { ends, dismiss };
}
