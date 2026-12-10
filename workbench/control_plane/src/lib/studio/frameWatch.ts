/**
 * The watch over the frames of custom screens (L1a fix round, P1-1, task 4785, and
 * L1b D6, task 4877).
 *
 * A srcdoc frame fires one `load` event. A second load means that the frame moved
 * itself to another document. `contentWindow` stays the same window after such a
 * move, so the bridge check of the window passes for the new page. The watch marks
 * the frame dead at the second load, or at the `left` event of the screen SDK,
 * whichever comes first. A dead frame stays dead: the page drops each later reply,
 * unmounts the frame and shows `frame_left` (`CustomScreen.tsx`).
 *
 * The beat (L1b D6). Screen code can call `document.open()` with no `close()`. That
 * erases the `pagehide` listener of the SDK, so `left` never comes, and a page that
 * holds its own `load` open sends no second load either. So the SDK also posts `beat`
 * on its nonce channel every {@link BEAT_EVERY_MS}. The page asks {@link FrameWatch.stale}
 * every {@link BEAT_CHECK_MS}, and a frame with no `beat` for more than {@link BEAT_LIMIT_MS}
 * dies. So a frame goes at most 10 s after its last `beat` (the limit plus one check).
 * The clock starts when the frame mounts ({@link FrameWatch.mount}), not at its first
 * `load`. The compile ends before the frame mounts, so a slow compile costs no time. A
 * screen can call `document.open()` before `load` and then move the frame, so a frame
 * that never loads still goes when no `beat` comes within the limit of the mount (fix
 * round, review P2). A first `load` or a `beat` moves the clock on, never back.
 * A screen that stops the timer of the SDK only kills its own frame.
 *
 * Fence: `frameWatch.test.ts`, `customScreenFrame.test.ts`, and the escape tests of
 * `e2e/studio-custom-screen.spec.ts`.
 */

/** The SDK posts `beat` this often. `ccBridge.ts` writes the same number into the SDK. */
export const BEAT_EVERY_MS = 2_000;
/** A frame with no `beat` for longer than this dies. */
export const BEAT_LIMIT_MS = 9_000;
/**
 * STU-CF-R2. A frame that has not loaded yet gets this long with no `beat`. The runtime, three, fiber and recharts
 * are about 2 MB of JS that the frame evaluates before its `load` event, and the evaluation blocks the timer of the
 * SDK. A slow machine can need more than {@link BEAT_LIMIT_MS}. So the first load has its own, longer limit.
 */
export const BEAT_FIRST_LOAD_LIMIT_MS = 30_000;
/**
 * STU-CF-R2. After the tab shows again, the page waits this long for the next `beat`. A hidden tab throttles the
 * timers of the frame, so its last `beat` can be old by minutes. The parent check can run before the frame beats.
 */
export const BEAT_GRACE_MS = 6_000;
/** The page checks each frame this often. With the limit, a frame goes within 10 s (L1b D6). */
export const BEAT_CHECK_MS = 1_000;

export interface FrameWatch {
  /** The frame is in the page at `now`, so its clock starts. A later call changes nothing. */
  mount(frame: object, now: number): void;
  /** Count one `load` of `frame` at `now`. True only at the moment the frame dies. */
  load(frame: object, now?: number): boolean;
  /** The frame said that its document goes. True only at the moment the frame dies. */
  left(frame: object): boolean;
  /** The SDK of `frame` posted `beat` at `now`. */
  beat(frame: object, now: number): void;
  /**
   * The page cannot trust the timers now, such as in a hidden tab, where the browser
   * slows them. The clock of a mounted or loaded `frame` starts again at `now`.
   */
  rest(frame: object, now: number): void;
  /**
   * The tab shows again at `now`. The frame gets {@link BEAT_GRACE_MS} to beat before the limit counts, and it never
   * counts the time that the tab was hidden (STU-CF-R2).
   */
  resume(frame: object, now: number): void;
  /**
   * True only at the moment `frame` dies: its clock started (mount, load or beat),
   * and no `beat` came for {@link BEAT_LIMIT_MS} before `now`. A load is not needed.
   */
  stale(frame: object, now: number): boolean;
  /** True for a frame that left its document. */
  isDead(frame: object): boolean;
}

/**
 * The watch of the frames of one page. With `codeFirst` (the fact of the org, STU-LAND review P0d of PR 4156) the
 * first load gets {@link BEAT_FIRST_LOAD_LIMIT_MS} and a tab that shows again gets {@link BEAT_GRACE_MS}. Off, each
 * frame keeps main's {@link BEAT_LIMIT_MS}, and `resume` changes nothing.
 */
export function createFrameWatch(opts: { codeFirst?: boolean } = {}): FrameWatch {
  const firstLoad = opts.codeFirst ? BEAT_FIRST_LOAD_LIMIT_MS : BEAT_LIMIT_MS;
  const loads = new WeakMap<object, number>();
  const lastBeat = new WeakMap<object, number>();
  const dead = new WeakSet<object>();
  const kill = (frame: object): boolean => {
    if (dead.has(frame)) return false;
    dead.add(frame);
    return true;
  };
  const later = (frame: object, now: number) => lastBeat.set(frame, Math.max(now, lastBeat.get(frame) ?? now));
  return {
    mount(frame, now) {
      if (!dead.has(frame) && !lastBeat.has(frame)) lastBeat.set(frame, now);
    },
    load(frame, now = Date.now()) {
      const n = (loads.get(frame) ?? 0) + 1;
      loads.set(frame, n);
      // The clock starts at the first load, even when a beat came before it.
      if (n === 1) later(frame, now);
      return n > 1 ? kill(frame) : false;
    },
    left: kill,
    beat(frame, now) {
      if (!dead.has(frame)) later(frame, now);
    },
    rest(frame, now) {
      if (!dead.has(frame) && lastBeat.has(frame)) later(frame, now);
    },
    resume(frame, now) {
      if (!opts.codeFirst) return;
      if (!dead.has(frame) && lastBeat.has(frame)) lastBeat.set(frame, Math.max(now + BEAT_GRACE_MS, lastBeat.get(frame) ?? 0));
    },
    stale(frame, now) {
      if (dead.has(frame)) return false;
      const last = lastBeat.get(frame);
      // Before its first load the frame may be busy with the evaluation of its scripts.
      const limit = loads.has(frame) ? BEAT_LIMIT_MS : firstLoad;
      return last !== undefined && now - last > limit ? kill(frame) : false;
    },
    isDead: (frame) => dead.has(frame),
  };
}
