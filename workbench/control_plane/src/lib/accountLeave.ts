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
 * Listeners today: the state queue of My Day's feed (`lib/shell/feedState.ts`).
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

/**
 * Tell each listener that this page leaves its account. Call it just before
 * the navigation. Each listener runs in its own `try`, so a throw never
 * blocks the navigation or the listeners after it.
 */
export function leaveAccount(): void {
  for (const cb of [...listeners]) {
    try {
      cb();
    } catch {
      /* a listener's failure must not keep the page on the old account */
    }
  }
}

const askers = new Set<() => boolean>();

/**
 * A form with text that is not saved asks here, before the act that changes the
 * account (CRX 10g-2). `beforeunload` alone is too late: the cookie names the next
 * account by then. *ask* answers true when the member may go. Returns the unsubscribe.
 */
export function onAccountAsk(ask: () => boolean): () => void {
  askers.add(ask);
  return () => {
    askers.delete(ask);
  };
}

/** True when each asker lets the account go. A throw of one never keeps a member here. */
export function mayLeaveAccount(): boolean {
  for (const ask of [...askers]) {
    try {
      if (!ask()) return false;
    } catch {
      /* a broken form must not trap the member */
    }
  }
  return true;
}
