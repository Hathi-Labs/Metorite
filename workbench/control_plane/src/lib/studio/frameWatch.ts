/**
 * The watch over the frames of custom screens (L1a fix round, P1-1, task 4785).
 *
 * A srcdoc frame fires one `load` event. A second load means that the frame moved
 * itself to another document. `contentWindow` stays the same window after such a
 * move, so the bridge check of the window passes for the new page. The watch marks
 * the frame dead at the second load, or at the `left` event of the screen SDK,
 * whichever comes first. A dead frame stays dead: the page drops each later reply,
 * unmounts the frame and shows `frame_left` (`CustomScreen.tsx`).
 *
 * Fence: `frameWatch.test.ts`, and the escape test of `e2e/studio-custom-screen.spec.ts`.
 */

export interface FrameWatch {
  /** Count one `load` of `frame`. True only at the moment the frame dies. */
  load(frame: object): boolean;
  /** The frame said that its document goes. True only at the moment the frame dies. */
  left(frame: object): boolean;
  /** True for a frame that left its document. */
  isDead(frame: object): boolean;
}

export function createFrameWatch(): FrameWatch {
  const loads = new WeakMap<object, number>();
  const dead = new WeakSet<object>();
  const kill = (frame: object): boolean => {
    if (dead.has(frame)) return false;
    dead.add(frame);
    return true;
  };
  return {
    load(frame) {
      const n = (loads.get(frame) ?? 0) + 1;
      loads.set(frame, n);
      return n > 1 ? kill(frame) : false;
    },
    left: kill,
    isDead: (frame) => dead.has(frame),
  };
}
