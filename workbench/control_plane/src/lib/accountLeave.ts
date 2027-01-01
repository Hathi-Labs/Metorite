/**
 * The one signal that this page is leaving its account (WS-58 MD-2b fix
 * round 2).
 *
 * An account switch changes the cookie first, and then it loads `/`. Between
 * the two, the page still runs as the leaving account, while every request
 * goes out as the next one. A part that WRITES the leaving account's state on
 * the way out (`pagehide`, an unmount) must stop before that. This module
 * tells it.
 *
 * ⚠️ It is a signal, and nothing more. `leaveAccount` does not touch the read
 * cache, wake a reader or close a pane. A cache clear here woke every mounted
 * reader of the leaving page, and each read went out as the next account
 * (fix round 1, measured). The page reloads anyway, and the reload is the one
 * reset that misses nothing (`accountSwitch.ts`, rule 3).
 *
 * Listeners today: the state queue of My Day's feed (`lib/shell/feedState.ts`)
 * and the lost presses of a quote (`app/crm/lib/quoteNext.ts`).
 * The company details form reads `accountHasLeft` before each request (task 7249), and the
 * quote form reads it before each write.
 * The question before the account changes is `lib/accountQuestion.ts`.
 * Fence: `accountLeave.test.ts` and `accountSwitchLeave.test.ts`.
 */

const listeners = new Set<() => void>();

/** Hear the page leave its account. Returns the unsubscribe. */
export function onAccountLeave(cb: () => void): () => void {
  listeners.add(cb);
  return () => {
    listeners.delete(cb);
  };
}

/** The cookie names another account than this page. Only a load of the page ends that. */
let gone = false;

/**
 * True after `leaveAccount`. The member can still stay on the page, because the question of the
 * browser at a reload has a "no". A write that starts then would go out as the next account.
 */
export function accountHasLeft(): boolean {
  return gone;
}

/** For tests: the page is new again. */
export function resetAccountLeft(): void {
  gone = false;
}

/**
 * Tell each listener that this page leaves its account. Call it as soon as the
 * cookie names another account, and before the navigation. Each listener runs in
 * its own `try`, so a throw never blocks the navigation or the listeners after it.
 */
export function leaveAccount(): void {
  gone = true;
  for (const cb of [...listeners]) {
    try {
      cb();
    } catch {
      /* a listener's failure must not keep the page on the old account */
    }
  }
}
