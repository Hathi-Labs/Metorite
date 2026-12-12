/**
 * The tile loader of the map part (STU-MAPS 11c). MapView gives each tile request to it.
 *
 * - **One call for each z/x/y.** The street map file holds the world to zoom 6 only, so past it the
 *   style source is `sparse`: MapLibre asks for the ancestor of a missing tile once for EACH child
 *   that misses. Twelve children of one zoom 6 tile ask for it twelve times. The loader joins the
 *   requests in flight and keeps a small LRU of the answers, a missing tile included.
 * - **One retry of a busy answer.** A 429 of the gateway, or `runtime_busy` of the lane of a screen
 *   frame (MAPS-1a D4), is a full queue, not a fault. The loader waits a short time and asks once
 *   more. A second busy answer, or any other error, fails the tile.
 *
 * It holds no engine and no DOM, so `tileLoader.test.ts` holds each rule.
 */

/** The bytes of one tile, or `null` for a tile that the file does not hold. */
export type TileBytes = ArrayBuffer | null;

/** True for an answer that means "the queue is full, ask again soon". */
export function isBusy(err: unknown): boolean {
  const e = err as { status?: unknown; code?: unknown } | null;
  return Boolean(e) && (e!.status === 429 || e!.code === "runtime_busy");
}

export interface TileLoaderOptions {
  /** The most tiles that the cache keeps. */
  maxEntries?: number;
  /** The most bytes that the cache keeps. */
  maxBytes?: number;
  /** The wait before the one retry of a busy answer, in ms. */
  retryDelayMs?: number;
  /** For a test: the timer of the retry. */
  sleep?: (ms: number) => Promise<void>;
}

export interface TileLoader {
  load(key: string): Promise<TileBytes>;
  /** How many calls of `fetchOne` ran. For a test and for a log. */
  readonly calls: number;
  readonly size: number;
}

/** A loader over `fetchOne`, which gets the bytes of one tile once. */
export function createTileLoader(fetchOne: (key: string) => Promise<TileBytes>, opts: TileLoaderOptions = {}): TileLoader {
  const maxEntries = opts.maxEntries ?? 512;
  const maxBytes = opts.maxBytes ?? 32 * 1024 * 1024;
  const retryDelayMs = opts.retryDelayMs ?? 400;
  const sleep = opts.sleep ?? ((ms: number) => new Promise<void>((r) => setTimeout(r, ms)));
  /** Insertion order is the order of use: a hit moves its key to the end. */
  const cache = new Map<string, TileBytes>();
  const inFlight = new Map<string, Promise<TileBytes>>();
  let bytes = 0;
  let calls = 0;

  const sizeOf = (v: TileBytes) => (v ? v.byteLength : 0);
  const remember = (key: string, value: TileBytes) => {
    if (sizeOf(value) > maxBytes) return;
    cache.set(key, value);
    bytes += sizeOf(value);
    for (const [k, v] of cache) {
      if (cache.size <= maxEntries && bytes <= maxBytes) break;
      cache.delete(k);
      bytes -= sizeOf(v);
    }
  };

  const fetchWithRetry = async (key: string): Promise<TileBytes> => {
    calls++;
    try {
      return await fetchOne(key);
    } catch (err) {
      if (!isBusy(err)) throw err;
      await sleep(retryDelayMs);
      calls++;
      return fetchOne(key);
    }
  };

  return {
    get calls() {
      return calls;
    },
    get size() {
      return cache.size;
    },
    load(key: string): Promise<TileBytes> {
      if (cache.has(key)) {
        const hit = cache.get(key)!;
        cache.delete(key);
        cache.set(key, hit);
        return Promise.resolve(hit === null ? null : hit.slice(0));
      }
      const pending = inFlight.get(key);
      if (pending) return pending.then((v) => (v === null ? null : v.slice(0)));
      const p = fetchWithRetry(key).then(
        (v) => {
          inFlight.delete(key);
          remember(key, v);
          return v;
        },
        (err: unknown) => {
          inFlight.delete(key);
          throw err;
        },
      );
      inFlight.set(key, p);
      return p.then((v) => (v === null ? null : v.slice(0)));
    },
  };
}
