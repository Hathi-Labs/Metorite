/**
 * What the "Saved" mark of Calendar settings knows (CAL-UX-1, task 6014).
 *
 * Each change goes out at once, so a text box never waits for the network.
 * Several writes can run together. This tracker follows all of them:
 * the mark says "Saved" only when none runs and none has failed. A key whose
 * write failed stays marked until a later write of that key succeeds.
 * "Try again" sends the value that the screen shows now, never an old patch.
 *
 * Fence: `settingsSave.test.ts`.
 */

export interface SaveState {
  /** Writes that run now. */
  running: number;
  /** Keys whose newest write failed. */
  failed: ReadonlySet<string>;
  /** At least one write succeeded since the window opened. */
  saved: boolean;
}

export function createSettingsSave<T extends object>(
  send: (patch: Partial<T>) => Promise<unknown> | void,
  onState: (s: SaveState) => void,
) {
  let running = 0;
  let seq = 0;
  let saved = false;
  const failed = new Set<string>();
  /** For each key, the number of the newest write that gave an answer. */
  const answered = new Map<string, number>();
  const emit = () => onState({ running, failed: new Set(failed), saved });

  async function change(patch: Partial<T>): Promise<void> {
    const mine = ++seq;
    const keys = Object.keys(patch);
    running += 1;
    let ok = true;
    try {
      const sent = send(patch);
      emit();
      await sent;
    } catch {
      ok = false;
    }
    running -= 1;
    for (const k of keys) {
      // An older answer says nothing about a newer write of the same key.
      if ((answered.get(k) ?? 0) > mine) continue;
      answered.set(k, mine);
      if (ok) failed.delete(k);
      else failed.add(k);
    }
    if (ok) saved = true;
    emit();
  }

  /** Send the failed keys again, with the values that `current` holds. */
  function retry(current: T): Promise<void> {
    const patch: Partial<T> = {};
    for (const k of failed) patch[k as keyof T] = current[k as keyof T];
    return failed.size ? change(patch) : Promise.resolve();
  }

  return { change, retry };
}

export const NOT_SAVED_WORDS = "That did not save. Try again.";
