"use client";

import { useEffect, useState } from "react";

/** How long a wait lasts before it shows (`DESIGN_SYSTEM.md` §11, M2). */
export const LATE_MS = 300;

/** True when `waiting` has been true for `LATE_MS`. A fast answer shows no loading mark. */
export function useLate(waiting: boolean, ms: number = LATE_MS): boolean {
  const [late, setLate] = useState(false);
  useEffect(() => {
    if (!waiting) return;
    const timer = setTimeout(() => setLate(true), ms);
    return () => {
      clearTimeout(timer);
      setLate(false);
    };
  }, [waiting, ms]);
  return waiting && late;
}
