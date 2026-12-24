"use client";

/**
 * The end lines of the runs of the rules over older mail (WS-17 EM-S11,
 * §14.4.6b) and of the cleaner sweeps (EM-S11b). `sortRunWatcher` in `lib/sortRun.ts` decides. This hook feeds it
 * the mailbox list of the page.
 */

import { useCallback, useEffect, useState } from "react";

import { getCleanupStatus, getProcessPastStatus } from "../lib/api";
import { type RunKind, type SortEnd, sortRunWatcher } from "../lib/sortRun";
import type { EmailAccount } from "../lib/types";

export function useSortRuns(accounts: ReadonlyArray<EmailAccount>, reread: () => unknown) {
  const [ends, setEnds] = useState<ReadonlyMap<string, SortEnd>>(() => new Map());
  const [watcher] = useState(() =>
    sortRunWatcher({
      status: (id, run) => (run === "sweep" ? getCleanupStatus(id) : getProcessPastStatus(id)),
      reread: () => void reread(),
      emit: setEnds,
      atMount: accounts,
    }),
  );
  useEffect(() => {
    watcher.start();
    return () => watcher.stop();
  }, [watcher]);
  useEffect(() => watcher.observe(accounts), [accounts, watcher]);
  const dismiss = useCallback((id: string, run: RunKind) => watcher.dismiss(id, run), [watcher]);
  // EM-S11b: the list that the page held when a sweep started. Until a new
  // list arrives, the page polls, so one failed read does not lose the sweep.
  const [expectedOn, setExpectedOn] = useState<ReadonlyArray<EmailAccount> | null>(null);
  const expect = useCallback(
    (id: string, run: RunKind) => {
      watcher.expect(id, run);
      setExpectedOn(accounts);
    },
    [watcher, accounts],
  );
  return { ends, dismiss, expect, awaiting: expectedOn === accounts };
}
