// ── The live count of each saved view (WS-53 CRM-UI-3) ─────────────────────
//
// A count costs one request for each chip. So this file bounds the cost:
//
// - At most `COUNT_CONCURRENCY` reads run at once, in the whole tab.
// - A count stays fresh for `COUNT_FRESH_MS`. A new render asks for nothing.
// - Many writes in a row cause one new read, `COUNT_SETTLE_MS` after the last.
// - A list that leaves the screen drops the reads that did not start.
//
// A chip shows a number only for a read that succeeded under its own key. A
// pending read, a failed read and a dropped value show none. So a late answer
// of an old filter cannot paint a chip.
//
// The app gives the targets: the chip id, a cache key that holds every input
// of the request, and the read. This file holds no URL and no table. Pure of
// React, so the vitest setup (no DOM) tests every rule
// (`app/crm/components/crmUI3.test.ts`). The hook is `useViewCounts.ts`.

import { isFresh, peek, read, subscribe } from "@/lib/dataCache";
import { coalesce } from "@/lib/useCachedResource";

/** The reads that run at once. A count is never more urgent than the list. */
export const COUNT_CONCURRENCY = 2;
/** A count younger than this is not read again. */
export const COUNT_FRESH_MS = 30_000;
/** How long a read waits for the next write of a burst. */
export const COUNT_SETTLE_MS = 800;

/** One chip to count. */
export type CountTarget = {
  /** The view id of the chip, or null for the default view. */
  id: string | null;
  /** The cache key. It must change when any input of the request changes. */
  key: string;
  /** The count, or null when the answer is no true count. A failure throws. */
  read: () => Promise<number | null>;
};

type Run = (job: () => Promise<void>) => void;

/** A queue that runs at most `max` jobs at once, in the order they came. */
export function createLimiter(max: number): Run {
  const queue: Array<() => Promise<void>> = [];
  let running = 0;
  const pump = () => {
    while (running < max && queue.length > 0) {
      const job = queue.shift()!;
      running += 1;
      void job()
        .catch(() => undefined)
        .finally(() => {
          running -= 1;
          pump();
        });
    }
  };
  return (job) => {
    queue.push(job);
    pump();
  };
}

const shared = createLimiter(COUNT_CONCURRENCY);

/** A whole number of 0 or more, or null. Nothing else is a count. */
export function countValue(value: unknown): number | null {
  return typeof value === "number" && Number.isInteger(value) && value >= 0 ? value : null;
}

/**
 * Read the count of each target, and read it again after a write drops it.
 * `onCount` gets null while a count is pending or after it failed. Returns
 * the cleanup. After the cleanup `onCount` is never called.
 */
export function watchCounts(
  targets: readonly CountTarget[],
  onCount: (key: string, value: number | null) => void,
  run: Run = shared,
): () => void {
  let live = true;
  const stops: Array<() => void> = [];
  // Two chips with one filter share one key, so they cost one read.
  for (const target of new Map(targets.map((t) => [t.key, t])).values()) {
    const { key } = target;
    let queued = false;
    const ask = () => {
      if (queued) return;
      queued = true;
      run(async () => {
        try {
          if (!live) return;
          await read(key, target.read, { ttl: COUNT_FRESH_MS });
          // Only a value that the cache kept is a count. A write during the
          // read can leave none.
          if (live) onCount(key, countValue(peek(key)?.data));
        } catch {
          if (live) onCount(key, null);
        } finally {
          queued = false;
        }
      });
    };
    const later = coalesce(ask, COUNT_SETTLE_MS);
    const off = subscribe(key, () => {
      const hit = peek(key);
      onCount(key, countValue(hit?.data));
      // No entry: a write dropped it.
      if (!hit) later.trigger();
    });
    stops.push(() => {
      off();
      later.cancel();
    });
    const hit = peek(key);
    if (hit && isFresh(hit, Date.now(), COUNT_FRESH_MS)) {
      onCount(key, countValue(hit.data));
    } else {
      onCount(key, null);
      ask();
    }
  }
  return () => {
    live = false;
    for (const stop of stops) stop();
  };
}

/** The count of each chip that has one. A chip with no count is not in the map. */
export function countsByChip(
  targets: readonly CountTarget[],
  values: Readonly<Record<string, number | null>>,
): Map<string | null, number> {
  const out = new Map<string | null, number>();
  for (const target of targets) {
    const value = values[target.key];
    if (typeof value === "number") out.set(target.id, value);
  }
  return out;
}

/**
 * The first `cap` items, in order. The item in effect is always one of them:
 * when it comes later, it takes the last place.
 */
export function withinCap<T>(items: readonly T[], inEffect: (item: T) => boolean, cap: number): T[] {
  const kept = items.slice(0, cap);
  const current = items.slice(cap).find(inEffect);
  if (current !== undefined && kept.length > 0) kept[kept.length - 1] = current;
  return kept;
}
