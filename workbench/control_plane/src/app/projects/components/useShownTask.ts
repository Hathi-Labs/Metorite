/**
 * Which task the card shows now, for a read or a save that lands late.
 *
 * It answers false for each id after the card is unmounted. Without that, a
 * late save opens a closed card again, or puts the last task back over the
 * next one.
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
