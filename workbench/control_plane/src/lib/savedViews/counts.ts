// ── The live count of each saved view (WS-53 CRM-UI-3) ─────────────────────
//
// A count costs one request for each chip. So this file bounds the cost:
//
// - At most `COUNT_CONCURRENCY` reads run at once, in the whole tab.
// - A read that takes longer than `COUNT_TIMEOUT_MS` is aborted. Its chip
//   shows no number, and its slot goes to the next read.
// - A count stays fresh for `COUNT_FRESH_MS`. A new render asks for nothing.
// - Many writes in a row cause one new read, `COUNT_SETTLE_MS` after the last.
// - A list that leaves the screen drops the reads that did not start.
//
// A count gets old with no timer. Two events read it again:
//
// - A write drops the counts (`dropCounts`). Each chip reads again, a failed
//   one too.
// - The list on screen finishes a read. The app offers that total
//   (`offerCount`), so the chip with the same request takes it with no
//   request, and it agrees with the list. Then `refresh` reads again each
//   count that is older than the fresh window, or older than the last
//   `markCountsStale` (the end of a sync).
//
// A chip shows a number only for a value that the cache kept under its own
// key. A pending read, a failed read and a dropped value show none. So a late
// answer of an old filter cannot paint a chip.
//
// The app gives the targets: the chip id, a cache key that holds every input
// of the request, and the read. This file holds no URL and no table. Pure of
// React, so the vitest setup (no DOM) tests every rule
// (`app/crm/components/crmUI3.test.ts`). The hook is `useViewCounts.ts`.

import { invalidate, isFresh, onClear, peek, put, read, subscribe } from "@/lib/dataCache";
import { coalesce } from "@/lib/useCachedResource";

/** The reads that run at once. A count is never more urgent than the list. */
export const COUNT_CONCURRENCY = 2;
/** A count younger than this is not read again. */
export const COUNT_FRESH_MS = 30_000;
/** How long a read waits for the next write of a burst. */
export const COUNT_SETTLE_MS = 800;
/** A read that takes longer is aborted, and it frees its slot. */
export const COUNT_TIMEOUT_MS = 15_000;

/** One chip to count. */
export type CountTarget = {
  /** The view id of the chip, or null for the default view. */
  id: string | null;
  /** The cache key. It must change when any input of the request changes. */
  key: string;
  /**
   * The count, or null when the answer is no true count. A failure throws.
   * The read gives `signal` to its fetch, so a read past the time limit stops.
   */
  read: (signal: AbortSignal) => Promise<number | null>;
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

// ── Drops, marks and offers ─────────────────────────────────────────────────

/** Counts each `dropCounts`. An offer from before a drop is refused. */
let drops = 0;
const dropWatchers = new Set<(prefix: string) => void>();
/** The time of the last `markCountsStale`, for each key prefix. */
const staleSince = new Map<string, number>();
// A new member starts with an empty cache, so no old mark applies.
onClear(() => staleSince.clear());

/**
 * Drop the counts under `prefix` after a write, and read them again. A chip
 * whose last read failed has no entry, so `invalidate` alone would not wake
 * it. This wakes it too.
 */
export function dropCounts(prefix: string): void {
  drops += 1;
  invalidate(prefix);
  for (const cb of [...dropWatchers]) cb(prefix);
}

/**
 * Say that each count under `prefix` that exists now can be old, for example
 * after a sync. The numbers stay, because the list on screen is of the same
 * age. The next `refresh` reads them again.
 */
export function markCountsStale(prefix: string): void {
  staleSince.set(prefix, Date.now());
}

/** What a list read notes before its request goes out. */
export type CountMark = { epoch: number; at: number };

/** Take a mark just before the request of a list read goes out. */
export function countMark(): CountMark {
  return { epoch: drops, at: Date.now() };
}

/**
 * Store a total that a list read carried, as the count of `key`. The caller
 * makes sure that the list read sent the request of the count, so the two
 * cannot disagree. Refused, and false, when:
 *
 * - the value is no count;
 * - a drop came after the mark, so the total can be older than a write;
 * - the cache holds a count that was stored after the mark.
 */
export function offerCount(key: string, value: unknown, mark: CountMark): boolean {
  const count = countValue(value);
  if (count === null || mark.epoch !== drops) return false;
  const held = peek(key);
  if (held && held.storedAt > mark.at) return false;
  put(key, count);
  return true;
}

function staleMarkOf(key: string): number {
  let at = -Infinity;
  for (const [prefix, when] of staleSince) if (key.startsWith(prefix) && when > at) at = when;
  return at;
}

// ── The watch ───────────────────────────────────────────────────────────────

/** The cleanup of a watch. `refresh` reads again each count that is old. */
export type CountWatch = (() => void) & { refresh: () => void };

/**
 * Read the count of each target, and read it again after a write drops it.
 * `onCount` gets null while a count is pending or after it failed. Returns
 * the cleanup, with `refresh`. After the cleanup `onCount` is never called.
 */
export function watchCounts(
  targets: readonly CountTarget[],
  onCount: (key: string, value: number | null) => void,
  run: Run = shared,
): CountWatch {
  let live = true;
  const stops: Array<() => void> = [];
  const refreshers: Array<() => void> = [];
  // Two chips with one filter share one key, so they cost one read.
  for (const target of new Map(targets.map((t) => [t.key, t])).values()) {
    const { key } = target;
    let queued = false;
    /** When the last read of this watch failed, or null. */
    let failedAt: number | null = null;
    /** `force`: read past a fresh entry, which a stale mark made old. */
    const ask = (force = false) => {
      if (queued) return;
      queued = true;
      run(async () => {
        const abort = new AbortController();
        let timer: ReturnType<typeof setTimeout> | undefined;
        try {
          if (!live) return;
          const limit = new Promise<never>((_, reject) => {
            timer = setTimeout(() => {
              abort.abort();
              reject(new Error("The count took too long."));
            }, COUNT_TIMEOUT_MS);
          });
          const reading = read(key, () => target.read(abort.signal), {
            ttl: COUNT_FRESH_MS,
            force,
          });
          // A read that lost the race still settles. Nobody waits for it.
          reading.catch(() => undefined);
          await Promise.race([reading, limit]);
          failedAt = null;
          // Only a value that the cache kept is a count. A write during the
          // read can leave none.
          if (live) onCount(key, countValue(peek(key)?.data));
        } catch {
          failedAt = Date.now();
          if (live) onCount(key, null);
        } finally {
          if (timer) clearTimeout(timer);
          queued = false;
        }
      });
    };
    const later = coalesce(() => ask(), COUNT_SETTLE_MS);
    const off = subscribe(key, () => {
      const hit = peek(key);
      onCount(key, countValue(hit?.data));
      // No entry: a write dropped it.
      if (!hit) later.trigger();
    });
    const onDrop = (prefix: string) => {
      // A key with an entry heard the drop through `subscribe`. A failed key
      // has no entry, so it hears it here.
      if (key.startsWith(prefix) && !peek(key)) later.trigger();
    };
    dropWatchers.add(onDrop);
    stops.push(() => {
      off();
      dropWatchers.delete(onDrop);
      later.cancel();
    });
    refreshers.push(() => {
      const now = Date.now();
      const hit = peek(key);
      if (hit) {
        if (!isFresh(hit, now, COUNT_FRESH_MS)) ask();
        else if (hit.storedAt <= staleMarkOf(key)) ask(true);
      } else if (failedAt === null || now - failedAt >= COUNT_FRESH_MS) {
        // A count that failed a short time ago is not asked again yet.
        ask();
      }
    });
    const hit = peek(key);
    if (hit && isFresh(hit, Date.now(), COUNT_FRESH_MS)) {
      onCount(key, countValue(hit.data));
    } else {
      onCount(key, null);
      ask();
    }
  }
  const stop = () => {
    live = false;
    for (const s of stops) s();
  };
  return Object.assign(stop, {
    refresh: () => {
      if (live) for (const r of refreshers) r();
    },
  });
}

/**
 * The list on screen finished a read. `key` is the count key of its request,
 * or null. The chip with that key takes the total, and then each old count
 * of the watch is read again. This is what the hook does with each list read.
 */
export function takeListTotal(
  watch: CountWatch | null,
  targets: readonly CountTarget[],
  key: string | null,
  total: unknown,
  mark: CountMark,
): void {
  if (key !== null && targets.some((t) => t.key === key)) offerCount(key, total, mark);
  watch?.refresh();
}

/**
 * The chips that can have a count, with the count of each one that has one
 * now. A pending or failed count is null. A chip that is not a target is not
 * in the map, so it keeps no room for a number.
 */
export function countsByChip(
  targets: readonly CountTarget[],
  values: Readonly<Record<string, number | null>>,
): Map<string | null, number | null> {
  const out = new Map<string | null, number | null>();
  for (const target of targets) {
    const value = values[target.key];
    out.set(target.id, typeof value === "number" ? value : null);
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
