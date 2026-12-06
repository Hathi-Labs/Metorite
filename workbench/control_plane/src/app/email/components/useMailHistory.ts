"use client";

/**
 * The gate and the count of the mail history of each mailbox (WS-17 HIST-3,
 * task 5264, §14.4.5b).
 *
 * The gate: `probeMailHistory` asks the extend route of HIST-2 with a body
 * that names no start (`lib/mailHistory.ts` explains the answers). A mailbox
 * is on only when the route says so, so the UI of the extend act stays dark
 * while `EMAIL_HISTORY_EXTEND` is off, and for a mailbox that the member
 * does not manage.
 *
 * The count: `GET .../storage/older` with `before` = now gives the stored
 * mail of each mailbox that is on. It reads again when the meter or the
 * phase of the mailbox changes.
 */

import { useEffect, useState } from "react";

import { previewOlderMail, probeMailHistory } from "../lib/api";
import type { HistoryStats } from "../lib/mailHistory";
import type { EmailAccount } from "../lib/types";

type Fields = Pick<EmailAccount, "id" | "storedBytes" | "importPhase">;

export interface MailHistoryGate {
  /** True when the extend act is on for this mailbox. */
  on: (id: string) => boolean;
  /** True when it is on for one mailbox or more. */
  any: boolean;
  /** The stored count of a mailbox that is on, or null before it answers. */
  stats: (id: string) => HistoryStats | null;
}

export function useMailHistory(accounts: ReadonlyArray<Fields>): MailHistoryGate {
  const ids = accounts.map((a) => a.id).join(",");
  const [on, setOn] = useState<Record<string, boolean>>({});
  const [counts, setCounts] = useState<Record<string, HistoryStats>>({});

  useEffect(() => {
    if (!ids) return;
    let cancelled = false;
    const list = ids.split(",");
    void Promise.all(list.map(async (id) => [id, await probeMailHistory(id)] as const)).then((rows) => {
      if (!cancelled) setOn(Object.fromEntries(rows));
    });
    return () => {
      cancelled = true;
    };
  }, [ids]);

  // One key for each mailbox that is on: its meter and its phase. A change
  // of either reads the count again.
  const statsKey = accounts
    .filter((a) => on[a.id])
    .map((a) => `${a.id}:${a.storedBytes ?? ""}:${a.importPhase ?? ""}`)
    .join(",");
  useEffect(() => {
    if (!statsKey) return;
    let cancelled = false;
    // `before` must be in the past, or the route answers 400.
    const before = new Date(Date.now() - 1000).toISOString();
    for (const part of statsKey.split(",")) {
      const id = part.split(":")[0];
      previewOlderMail(id, before)
        .then((p) => {
          if (!cancelled) setCounts((c) => ({ ...c, [id]: { messages: p.messages } }));
        })
        .catch(() => {
          /* The line then shows no count. */
        });
    }
    return () => {
      cancelled = true;
    };
  }, [statsKey]);

  return {
    on: (id) => on[id] === true,
    any: Object.values(on).some(Boolean),
    stats: (id) => counts[id] ?? null,
  };
}
