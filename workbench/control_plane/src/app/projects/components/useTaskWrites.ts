/**
 * The open card reads again after a status change or a new subtask (WS-39
 * SP-8b): a tick or an add on the Plan tab, a drag or a menu on the Board.
 *
 * *on* is the plan flag. Off, nothing listens, so no read goes out. *raise*
 * asks for a read only. A read writes nothing, so no loop starts.
 */
import { useEffect, useRef } from "react";

import { onTaskWrite } from "../lib/api";

export function useTaskWrites(on: boolean, raise: () => void): void {
  const latest = useRef(raise);
  useEffect(() => {
    latest.current = raise;
  });
  useEffect(() => (on ? onTaskWrite(() => latest.current()) : undefined), [on]);
}
