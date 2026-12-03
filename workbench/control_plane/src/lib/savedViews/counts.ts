// ── The live count of each saved view (WS-53 CRM-UI-3) ─────────────────────
//
// The rule: a chip never shows a number that can disagree with the list or
// board that the member just read. So each read of the list on screen reads
// the counts of its chips again (`recountAfterListRead`), and a write or a
// Refresh does too (`dropCounts`). Each trigger starts a new generation. It
// hides each number at once, and a read that started before it never paints.
//
// The cost has a bound:
//
// - At most `COUNT_CONCURRENCY` reads run at once, in the whole tab.
// - The triggers of one screen load make one round, `COUNT_SETTLE_MS` after
//   the last one. A round reads each count once.
// - A watch has at most one round in flight and one queued. The reads of an
//   old round that did not start send nothing.
// - A list read does not read a count that failed less than `COUNT_RETRY_MS`
//   before. A write and a Refresh do.
// - A read that takes longer than `COUNT_TIMEOUT_MS` is aborted. Its chip
//   shows no number, and its slot goes to the next read.
// - No timer polls.
//
// The app gives the targets: the chip id, a key that holds the member, the
// organization and every input of the request, and the read. This file holds
// no URL and no table. Pure of React, so the vitest setup (no DOM) tests every
// rule (`app/crm/components/crmUI3.test.ts`). The hook is `useViewCounts.ts`.

import { onClear } from "@/lib/dataCache";
import { coalesce } from "@/lib/useCachedResource";

/** The reads that run at once. A count is never more urgent than the list. */
export const COUNT_CONCURRENCY = 2;
/** How long a round waits for the next trigger of the same screen load. */
export const COUNT_SETTLE_MS = 250;
/** A read that takes longer is aborted, and it frees its slot. */
export const COUNT_TIMEOUT_MS = 15_000;
/** A list read does not read a count that failed less than this before. */
export const COUNT_RETRY_MS = 30_000;

/** One chip to count. */
export type CountTarget = {
  /** The view id of the chip, or null for the default view. */
  id: string | null;
  /** The key. It must change when any input of the request changes. */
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

// ── The triggers ────────────────────────────────────────────────────────────

type Watch = { keys: string[]; recount: (failedToo: boolean) => void; hide: () => void };

const watches = new Set<Watch>();
// A new member starts with no number, and an answer from before is refused.
onClear(() => {
  for (const watch of [...watches]) watch.hide();
});

function trigger(prefix: string, failedToo: boolean): void {
  for (const watch of [...watches]) {
    if (watch.keys.some((key) => key.startsWith(prefix))) watch.recount(failedToo);
  }
}

/** A write or a Refresh: read each count under `prefix` again, a failed one too. */
export function dropCounts(prefix: string): void {
  trigger(prefix, true);
}

/**
 * The list or board on screen finished a read, with an answer or a failure.
 * Read each count under `prefix` again, but for one that failed a short time
 * ago.
 */
export function recountAfterListRead(prefix: string): void {
  trigger(prefix, false);
}

// ── The watch ───────────────────────────────────────────────────────────────

/**
 * Read the count of each target, and read it again at each trigger.
 * `onCount` gets null while a count is pending or after it failed. Returns
 * the cleanup. After the cleanup `onCount` is never called.
 */
export function watchCounts(
  targets: readonly CountTarget[],
  onCount: (key: string, value: number | null) => void,
  run: Run = shared,
): () => void {
  // Two chips with one filter share one key, so they cost one read.
  const unique = [...new Map(targets.map((t) => [t.key, t])).values()];
  let live = true;
  /** One more at each trigger. An answer of an older generation never paints. */
  let generation = 0;
  /** The reads of the round in flight that did not end. */
  let pending = 0;
  let queued = false;
  /** The next round reads a count that failed a short time ago too. */
  let failedToo = true;
  const failedAt = new Map<string, number>();

  const readOne = async (target: CountTarget, mine: number) => {
    const abort = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    try {
      const limit = new Promise<never>((_, reject) => {
        timer = setTimeout(() => {
          abort.abort();
          reject(new Error("The count took too long."));
        }, COUNT_TIMEOUT_MS);
      });
      const reading = target.read(abort.signal);
      // A read that lost the race still settles. Nobody waits for it.
      reading.catch(() => undefined);
      const value = await Promise.race([reading, limit]);
      failedAt.delete(target.key);
      if (live && mine === generation) onCount(target.key, countValue(value));
    } catch {
      // The number stays hidden.
      failedAt.set(target.key, Date.now());
    } finally {
      if (timer) clearTimeout(timer);
    }
  };

  const round = () => {
    if (!live) return;
    if (pending > 0) {
      queued = true;
      return;
    }
    const mine = generation;
    const all = failedToo;
    failedToo = false;
    const now = Date.now();
    for (const target of unique) {
      const failed = failedAt.get(target.key);
      if (!all && failed !== undefined && now - failed < COUNT_RETRY_MS) continue;
      pending += 1;
      run(async () => {
        try {
          // A newer trigger came before this read started: it sends nothing.
          if (live && mine === generation) await readOne(target, mine);
        } finally {
          pending -= 1;
          if (pending === 0 && queued) {
            queued = false;
            round();
          }
        }
      });
    }
  };
  const later = coalesce(round, COUNT_SETTLE_MS);

  const hide = () => {
    generation += 1;
    for (const target of unique) onCount(target.key, null);
  };
  const watch: Watch = {
    keys: unique.map((t) => t.key),
    hide,
    recount: (failed) => {
      hide();
      if (failed) failedToo = true;
      later.trigger();
    },
  };
  watches.add(watch);
  for (const target of unique) onCount(target.key, null);
  later.trigger();
  return () => {
    live = false;
    watches.delete(watch);
    later.cancel();
  };
}

/** What a chip draws: the count or null, and the number whose width it keeps. */
export type ChipCount = { value: number | null; room: number };

/**
 * The chips that can have a count, with what each draws. A pending or failed
 * count has the value null, and keeps the room of its last number (or 0), so
 * the chip does not move. A chip that is not a target is not in the map, so it
 * keeps no room.
 */
export function countsByChip(
  targets: readonly CountTarget[],
  values: Readonly<Record<string, number | null>>,
  rooms: Readonly<Record<string, number>>,
): Map<string | null, ChipCount> {
  const out = new Map<string | null, ChipCount>();
  for (const target of targets) {
    const value = values[target.key];
    out.set(
      target.id,
      typeof value === "number" ? { value, room: value } : { value: null, room: rooms[target.key] ?? 0 },
    );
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
