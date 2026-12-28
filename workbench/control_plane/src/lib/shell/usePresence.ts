"use client";

/**
 * The shell's record of the module on the screen (USG-2, task 7035).
 *
 * Spec: `project-docs/specs/operator_usage_analytics.md` §5.1. It sends at a
 * module change, and then once a minute. It sends only while the tab is visible
 * and the person acted in the last 60 s. A page load has no act yet, so its send
 * waits for the first one.
 *
 * 🔴 It reads THAT an act occurred. It never reads the key, the target or the
 * text. The body holds the answer of `usageKey` only.
 *
 * It never disturbs a page. A send runs beside the page, it has a limit of 3 s
 * and no retry, and each error goes nowhere. The answer `{"on": false}` stops
 * the hook until the next page load.
 *
 * `scroll` is not in `ACTS`, because a page scrolls by itself while a chat
 * streams. The wheel, a touch and a pointer are the acts of a person.
 *
 * Fence: `usePresence.test.ts`.
 */
import { useEffect, useRef } from "react";

import { isChromeless } from "@/lib/nav";

import { usageKey, type UsageKey } from "./usageKey";

const EVERY_MS = 60_000;
const IDLE_MS = 60_000;
const LIMIT_MS = 3_000;
const ACTS = ["pointerdown", "pointermove", "keydown", "wheel", "touchmove"] as const;
const LISTEN = { capture: true, passive: true } as const;

/** The gateway said "off". It holds for this page load, over each mount. */
let off = false;

/** For the test: a new page load. */
export function newPageLoad(): void {
  off = false;
}

type Presence = { moved: (path: string) => void; stop: () => void };

function startPresence(): Presence {
  let path: string | null = null;
  let last = "";
  let actedAt = Number.NEGATIVE_INFINITY;
  let waiting = false;
  let timer: ReturnType<typeof setInterval> | undefined;

  function stop(): void {
    clearInterval(timer);
    for (const act of ACTS) window.removeEventListener(act, acted, LISTEN);
  }

  async function send(key: UsageKey): Promise<void> {
    try {
      const res = await fetch("/api/usage/presence", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(key),
        cache: "no-store",
        signal: AbortSignal.timeout(LIMIT_MS),
      });
      if (!res.ok) return;
      const answer = (await res.json()) as { on?: unknown } | null;
      if (answer?.on === false) {
        off = true;
        stop();
      }
    } catch {
      // No retry and no word to the person. The next minute sends again.
    }
  }

  function trySend(): void {
    const key = path === null ? null : usageKey(path, window.location.search);
    if (off || !key || document.visibilityState !== "visible") return;
    if (Date.now() - actedAt > IDLE_MS) return;
    waiting = false;
    void send(key);
  }

  function acted(): void {
    actedAt = Date.now();
    if (waiting) trySend();
  }

  function moved(next: string): void {
    path = next;
    const key = usageKey(next, window.location.search);
    const now = key ? `${key.module}|${key.app_id ?? ""}` : "";
    if (now === last) return;
    last = now;
    waiting = key !== null;
    clearInterval(timer);
    if (!key) return;
    timer = setInterval(trySend, EVERY_MS);
    trySend();
  }

  for (const act of ACTS) window.addEventListener(act, acted, LISTEN);
  return { moved, stop };
}

export function usePresence(pathname: string | null, email: string | null): void {
  const path = pathname && email && !isChromeless(pathname) ? pathname : null;
  const running = path !== null;
  const presence = useRef<Presence | null>(null);
  useEffect(() => {
    if (!running || off) return;
    const mine = startPresence();
    presence.current = mine;
    return () => {
      mine.stop();
      presence.current = null;
    };
  }, [running, email]);
  useEffect(() => {
    if (path !== null) presence.current?.moved(path);
  }, [path, email]);
}
