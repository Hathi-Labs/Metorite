/**
 * Which task the card shows now, for a read or a save that lands late.
 *
 * One rule covers each late answer. The card takes it into its own state only
 * for the task that it still shows: this hook. The page takes it into the open
 * card only for that same task: `onlyOpen`. The board row takes it each time.
 * Without the rule, a late save opens a closed card again, or puts the last
 * task back over the next one.
 *
 * It answers false for each id after the card is unmounted.
 */
import { useCallback, useEffect, useRef } from "react";

export function useShownTask(taskId: string): (id: string) => boolean {
  const shown = useRef<string | null>(taskId);
  useEffect(() => {
    shown.current = taskId;
    return () => {
      shown.current = null;
    };
  }, [taskId]);
  return useCallback((id: string) => shown.current === id, []);
}
