"use client";

import { useSyncExternalStore } from "react";

/**
 * The clock, by the minute, on the client only. The server renders no time,
 * because its zone is not the member's, and a greeting that changes during
 * hydration is a mismatch.
 *
 * My Day and the Aroh Home (AROH-10e, task 6049) read it. It moved here from
 * `MyDayPage.tsx` with no change, so Home has one clock.
 */
export function useMinute(): Date | null {
  const minute = useSyncExternalStore(
    (notify) => {
      const id = window.setInterval(notify, 30_000);
      return () => window.clearInterval(id);
    },
    () => Math.floor(Date.now() / 60_000),
    () => null,
  );
  return minute === null ? null : new Date(minute * 60_000);
}
