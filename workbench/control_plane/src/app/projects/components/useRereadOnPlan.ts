"use client";

/**
 * The open card reads again after a plan write or its undo (WS-39 EM-3). An
 * answer that lands after the card closed, or after it showed another task, is
 * dropped.
 */
import { useEffect, useRef } from "react";

export function useRereadOnPlan<T>(
  reread: number,
  taskId: string,
  load: (id: string) => Promise<T>,
  onRead: (fresh: T) => void,
  onError: (message: string) => void,
): void {
  const readAt = useRef(reread);
  const live = useRef<() => void>(() => {});
  useEffect(() => {
    if (readAt.current === reread) return;
    readAt.current = reread;
    // A newer read wins. The one before it is late from now on.
    live.current();
    let current = true;
    live.current = () => {
      current = false;
    };
    void load(taskId).then(
      (fresh) => {
        if (current) onRead(fresh);
      },
      (err: Error) => {
        if (current) onError(String(err.message));
      },
    );
    // Only a new `reread` asks. The other values are the ones of that moment.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reread]);
  // Another task, or no card: the answer in flight is nobody's.
  useEffect(() => () => live.current(), [taskId]);
}

/** The state update of a card read: only the card that is still open takes it. */
export function onlyOpen<T extends { id: string }>(fresh: T): (open: T | null) => T | null {
  return (open) => (open?.id === fresh.id ? fresh : open);
}
