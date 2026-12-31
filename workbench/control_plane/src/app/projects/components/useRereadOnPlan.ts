"use client";

/**
 * The open card reads again after a plan write or its undo (WS-39 EM-3). An
 * answer that lands after the card closed, or after it showed another task, is
 * dropped.
 */
import { useEffect, useRef } from "react";

import { useShownTask } from "./useShownTask";

export function useRereadOnPlan<T>(
  reread: number,
  taskId: string,
  load: (id: string) => Promise<T>,
  onRead: (fresh: T) => void,
  onError: (message: string) => void,
): void {
  const readAt = useRef(reread);
  const shown = useShownTask(taskId);
  const asked = useRef(0);
  useEffect(() => {
    if (readAt.current === reread) return;
    readAt.current = reread;
    // A newer read wins. The one before it is late from now on.
    const at = ++asked.current;
    const takes = () => at === asked.current && shown(taskId);
    void load(taskId).then(
      (fresh) => {
        if (takes()) onRead(fresh);
      },
      (err: Error) => {
        if (takes()) onError(String(err.message));
      },
    );
    // Only a new `reread` asks. The other values are the ones of that moment.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reread]);
}

interface Versioned {
  id: string;
  updated_at?: string | null;
}

/**
 * True when *next* is an older read of the row than *held*. The answers of two
 * requests can land in any order. An equal time is not older. The server writes
 * microseconds, which `Date.parse` drops, so equal lengths compare as text.
 */
export function isOlder(next: Versioned, held: Versioned): boolean {
  const a = next.updated_at;
  const b = held.updated_at;
  if (!a || !b) return false;
  const apart = Date.parse(a) - Date.parse(b);
  if (apart) return apart < 0;
  return a.length === b.length && a < b;
}

/** The state update of a card read: only the card that is still open takes it,
 *  and only when the answer is not older than what it shows. */
export function onlyOpen<T extends Versioned>(fresh: T): (open: T | null) => T | null {
  return (open) => (open?.id === fresh.id && !isOlder(fresh, open) ? fresh : open);
}

/** The same rule for the row of a list: merge a card read into its row. */
export function intoRow(fresh: Versioned): <T extends Versioned>(row: T) => T {
  return <T extends Versioned>(row: T): T =>
    row.id === fresh.id && !isOlder(fresh, row) ? { ...row, ...fresh } : row;
}
