import { useEffect, useRef } from "react";

import { focusLandmark } from "@/components/ui/Modal";

/**
 * The keyboard place of a list with a "Show more" button (WS-39 LOG-1, LOG-7).
 *
 * "Show more" is disabled while it loads, and it goes with the last page. A
 * browser then drops the focus to the body, and a keyboard loses its place.
 * So the focus goes to the first older row, or back to the button when no
 * row came. A focus that the reader moved stays.
 *
 * `row` is the selector of one row inside the list.
 */
export function useOlderFocus<L extends HTMLElement>(loadingMore: boolean, count: number, row: string) {
  const list = useRef<L>(null);
  const bar = useRef<HTMLDivElement>(null);
  /** The number of rows when the older page was asked for. Null at rest. */
  const asked = useRef<number | null>(null);
  useEffect(() => {
    if (loadingMore) {
      asked.current ??= count;
      return;
    }
    const from = asked.current;
    asked.current = null;
    const active = document.activeElement;
    if (from === null || (active && active !== document.body && !bar.current?.contains(active))) return;
    const target =
      count > from
        ? list.current?.querySelectorAll<HTMLElement>(row)[from]
        : bar.current?.querySelector<HTMLElement>("button");
    if (target) focusLandmark(target);
  }, [loadingMore, count, row]);
  return { list, bar };
}
