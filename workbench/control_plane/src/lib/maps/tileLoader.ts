/**
 * The tile loader of the map part (STU-MAPS 11c). MapView gives each tile request to it.
 *
 * - **One call for each z/x/y.** The street map file holds the world to zoom 6 only, so past it the
 *   style source is `sparse`: MapLibre asks for the ancestor of a missing tile once for EACH child
 *   that misses. Twelve children of one zoom 6 tile ask for it twelve times. The loader joins the
 *   requests in flight and keeps a small LRU of the answers, a missing tile included.
 * - **A stale tile stops.** Each request that joins a call is one waiter, with its own signal. When
 *   MapLibre no longer needs a tile, it aborts the signal. The loader aborts the call when every
 *   waiter of it has aborted, so a quick move does not wait for the tiles of the old view.
 * - **A retry only when the answer asks for one** (`retryDelay`). `runtime_busy` of the lane of a
 *   screen frame (MAPS-1a D4) is a full queue: the loader asks once more after a short wait. A 429
 *   of the gateway comes from the member or org cap of `door_limiter`, which counts each refused
 *   call in fixed windows, or from a process budget of `process_cap` (MAPS-CAP: the calls or the
 *   leaf parses, or the share of the org in either, each one second long). So the loader asks
 *   once more only after the `Retry-After` of the answer, and with no `Retry-After` it does not
 *   ask again. A second refusal, or any other error, fails the tile.
 *
 * It holds no engine and no DOM, so `tileLoader.test.ts` holds each rule.
 */

/** The bytes of one tile, or `null` for a tile that the file does not hold. */
export type TileBytes = ArrayBuffer | null;

/** The wait before the one retry of `runtime_busy`, in ms. */
export const BUSY_RETRY_MS = 400;
/** The longest `Retry-After` that a retry waits for, in ms. A longer one fails the request now. */
export const MAX_RETRY_AFTER_MS = 5_000;

/**
 * The wait before the one retry of a failed request, in ms, or `null` for no retry. `runtime_busy`
 * waits `BUSY_RETRY_MS`. A 429 waits its `retryAfterMs` (the `Retry-After` header) when it is at
 * most `MAX_RETRY_AFTER_MS`. Each other error gets no retry.
 */
export function retryDelay(err: unknown): number | null {
  const e = err as { status?: unknown; code?: unknown; retryAfterMs?: unknown } | null;
  if (!e) return null;
  if (e.code === "runtime_busy") return BUSY_RETRY_MS;
  if (e.status !== 429) return null;
  const wait = e.retryAfterMs;
  return typeof wait === "number" && Number.isFinite(wait) && wait >= 0 && wait <= MAX_RETRY_AFTER_MS ? wait : null;
}

/**
 * What a failed probe of the street map means (`probe` of `MapView.tsx`, CRX 11c-b). The rule reads the HTTP status
 * of the error only, so a page and a screen frame give the same verdict for the same answer:
 *
 * - `off`: 404, the org has neither map flag.
 * - `busy`: 429, the cap of the gateway, or a full lane of a screen frame.
 * - `auth`: 401 or 403, no session or no access.
 * - `down`: no status (the fetch threw, the probe timed out, or the lane could not send it), or 502, 503 or 504.
 * - `tile`: any other answer. The server answered for this one tile, so the map stays.
 */
export type ProbeVerdict = "off" | "busy" | "auth" | "down" | "tile";

export function probeVerdict(err: unknown): ProbeVerdict {
  const status = (err as { status?: unknown } | null)?.status;
  if (status === 404) return "off";
  if (status === 429) return "busy";
  if (status === 401 || status === 403) return "auth";
  if (status === undefined || status === 502 || status === 503 || status === 504) return "down";
  return "tile";
}

/** The error of a request that its caller aborted. MapLibre ignores the answer of an aborted tile. */
export function abortError(): Error {
  const err = new Error("The map no longer needs this request");
  err.name = "AbortError";
  return err;
}

/** Wait `ms`, or reject at once when `signal` aborts. */
export function sleepFor(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise<void>((resolve, reject) => {
    if (signal?.aborted) return reject(abortError());
    const onAbort = () => {
      clearTimeout(timer);
      reject(abortError());
    };
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

/** Run `call`, and once more after `retryDelay` of its error. An abort during the wait stops it. */
export async function withRetry<T>(call: () => Promise<T>, signal?: AbortSignal, sleep = sleepFor): Promise<T> {
  try {
    return await call();
  } catch (err) {
    const wait = signal?.aborted ? null : retryDelay(err);
    if (wait === null) throw err;
    await sleep(wait, signal);
    if (signal?.aborted) throw abortError();
    return call();
  }
}

export interface TileLoaderOptions {
  /** The most tiles that the cache keeps. */
  maxEntries?: number;
  /** The most bytes that the cache keeps. */
  maxBytes?: number;
  /** For a test: the timer of the retry. */
  sleep?: (ms: number, signal?: AbortSignal) => Promise<void>;
}

export interface TileLoader {
  /** The bytes of one tile. An abort of `signal` rejects this request with an `AbortError`. */
  load(key: string, signal?: AbortSignal): Promise<TileBytes>;
  /** Forget each missing tile that the cache keeps. Try again calls it. */
  clearMisses(): void;
  /** How many calls of `fetchOne` ran. For a test and for a log. */
  readonly calls: number;
  /** How many calls the loader aborted, because no waiter needed them. */
  readonly aborts: number;
  readonly size: number;
}

interface Flight {
  controller: AbortController;
  waiters: number;
  answer: Promise<TileBytes>;
}

/** A loader over `fetchOne`, which gets the bytes of one tile once. */
export function createTileLoader(
  fetchOne: (key: string, signal: AbortSignal) => Promise<TileBytes>,
  opts: TileLoaderOptions = {},
): TileLoader {
  const maxEntries = opts.maxEntries ?? 512;
  const maxBytes = opts.maxBytes ?? 32 * 1024 * 1024;
  const sleep = opts.sleep ?? sleepFor;
  /** Insertion order is the order of use: a hit moves its key to the end. */
  const cache = new Map<string, TileBytes>();
  const inFlight = new Map<string, Flight>();
  let bytes = 0;
  let calls = 0;
  let aborts = 0;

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
  const copy = (v: TileBytes) => (v === null ? null : v.slice(0));

  const start = (key: string): Flight => {
    const controller = new AbortController();
    const flight: Flight = {
      controller,
      waiters: 0,
      answer: withRetry(
        () => {
          calls++;
          return fetchOne(key, controller.signal);
        },
        controller.signal,
        sleep,
      ).then(
        (v) => {
          if (inFlight.get(key) === flight) inFlight.delete(key);
          if (!controller.signal.aborted) remember(key, v);
          return v;
        },
        (err: unknown) => {
          if (inFlight.get(key) === flight) inFlight.delete(key);
          throw err;
        },
      ),
    };
    // Each waiter handles the answer. This keeps a call that every waiter left from a stray rejection.
    flight.answer.catch(() => undefined);
    inFlight.set(key, flight);
    return flight;
  };

  return {
    get calls() {
      return calls;
    },
    get aborts() {
      return aborts;
    },
    get size() {
      return cache.size;
    },
    clearMisses() {
      for (const [k, v] of cache) if (v === null) cache.delete(k);
    },
    load(key: string, signal?: AbortSignal): Promise<TileBytes> {
      if (signal?.aborted) return Promise.reject(abortError());
      if (cache.has(key)) {
        const hit = cache.get(key)!;
        cache.delete(key);
        cache.set(key, hit);
        return Promise.resolve(copy(hit));
      }
      const flight = inFlight.get(key) ?? start(key);
      flight.waiters++;
      return new Promise<TileBytes>((resolve, reject) => {
        let settled = false;
        const leave = () => {
          settled = true;
          flight.waiters--;
          signal?.removeEventListener("abort", onAbort);
        };
        const onAbort = () => {
          if (settled) return;
          leave();
          if (flight.waiters === 0 && !flight.controller.signal.aborted) {
            // No request needs this call now. A later ask for the key starts a new call.
            if (inFlight.get(key) === flight) inFlight.delete(key);
            aborts++;
            flight.controller.abort();
          }
          reject(abortError());
        };
        signal?.addEventListener("abort", onAbort, { once: true });
        flight.answer.then(
          (v) => {
            if (settled) return;
            leave();
            resolve(copy(v));
          },
          (err: unknown) => {
            if (settled) return;
            leave();
            reject(err);
          },
        );
      });
    },
  };
}
