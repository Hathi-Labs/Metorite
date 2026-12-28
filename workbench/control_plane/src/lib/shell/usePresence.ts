"use client";

/**
 * The shell's record of the module on the screen (USG-2, task 7035).
 *
 * Spec: `project-docs/specs/operator_usage_analytics.md` §5.1. It sends at a
 * module change, and then once a minute. It sends only while the tab is visible
 * and the person acted in the last 60 s. The send of a new minute also needs an
 * act after the last send, so one act gives one send. A page load has no act yet,
 * so its send waits for the first one.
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
 * The acts inside a custom app stay in its frame, and nothing reads the frame.
 * The move of the focus into a frame is ONE act. An open app is not a person at
 * work, so the focus alone gives no more minutes.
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
  let sentAt = Number.NEGATIVE_INFINITY;
  let waiting = false;
  let timer: ReturnType<typeof setInterval> | undefined;
  let looking: ReturnType<typeof setTimeout> | undefined;

  function stop(): void {
    clearInterval(timer);
    clearTimeout(looking);
    for (const act of ACTS) window.removeEventListener(act, acted, LISTEN);
    window.removeEventListener("blur", blurred);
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

  function trySend(newMinute = false): void {
    const key = path === null ? null : usageKey(path, window.location.search);
    if (off || !key) return;
    // A skip waits for the next act, so a person who comes back is seen at once.
    const idle = Date.now() - actedAt > IDLE_MS || (newMinute && actedAt <= sentAt);
    waiting = document.visibilityState !== "visible" || idle;
    if (waiting) return;
    sentAt = Date.now();
    void send(key);
  }

  function acted(): void {
    actedAt = Date.now();
    if (!waiting) return;
    trySend();
    if (!waiting) every();
  }

  /** The next send is one minute from now. */
  function every(): void {
    clearInterval(timer);
    timer = setInterval(() => trySend(true), EVERY_MS);
  }

  /** Some browsers set `activeElement` after the event, so this looks a tick later. */
  function blurred(): void {
    clearTimeout(looking);
    looking = setTimeout(() => {
      if (document.activeElement?.tagName === "IFRAME") acted();
    }, 0);
  }

  function moved(next: string): void {
    path = next;
    const key = usageKey(next, window.location.search);
    const now = key ? `${key.module}|${key.app_id ?? ""}` : "";
    if (now === last) return;
    last = now;
    waiting = key !== null;
    clearInterval(timer);
    if (!key || off) return;
    every();
    trySend();
  }

  for (const act of ACTS) window.addEventListener(act, acted, LISTEN);
  window.addEventListener("blur", blurred);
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
