// ── Is the form on a website? (CRM-M10-UX-5, task 5015) ────────────────────
//
// The server keeps the websites that loaded a live form (`seen_on`,
// `routes/crm/form_seen.py`). This file turns them into the states of the
// Share tab, says in plain words why a form does not show up (FX-30 to FX-34,
// FX-41), and holds the watch that reads again while the tab is open.
//
// ⚠️ A website of `seen_on` is a claim of a browser, and anybody can send one. It
// is drawn as text only. No file makes a link of it.

import { accentForHue, type StatusAccent } from "@/lib/statusAccent";
import { agoLabel } from "../syncHealth";
import type { FormEmbed, SeenOn } from "./types";

/** A form that no website loaded for this long is "Not seen for a while". */
export const STALE_DAYS = 14;

/** `unknown`: the read failed, and no read before it found a website. */
export type ConnectionState = "waiting" | "connected" | "stale" | "unknown";

export type Connection = { state: ConnectionState; newest: SeenOn | null };

/** The state of a live form. The server gives the newest website first. */
export function connectionOf(seen: readonly SeenOn[] | undefined, nowMs: number, failed = false): Connection {
  const newest = seen?.[0] ?? null;
  if (!newest) return { state: failed ? "unknown" : "waiting", newest: null };
  const days = (nowMs - new Date(newest.last_at).getTime()) / 86_400_000;
  return { state: days > STALE_DAYS ? "stale" : "connected", newest };
}

const CHIPS: Record<ConnectionState, { label: string; hue: "gray" | "green" | "amber" }> = {
  waiting: { label: "Waiting", hue: "gray" },
  connected: { label: "Connected", hue: "green" },
  stale: { label: "Not seen", hue: "amber" },
  unknown: { label: "Not checked", hue: "amber" },
};

export function connectionChip(state: ConnectionState): { label: string; accent: StatusAccent } {
  return { label: CHIPS[state].label, accent: accentForHue(CHIPS[state].hue) };
}

export const seenAgo = (seen: Pick<SeenOn, "last_at">, nowMs: number): string => agoLabel(seen.last_at, nowMs);

/** The title and the line of a state. `watching`: the tab still reads by itself. `failed`: the last read failed. */
export function connectionWords(c: Connection, nowMs: number, watching: boolean, failed = false): { title: string; line: string } {
  const next = watching ? "We try again by itself." : "Check again.";
  if (c.state === "unknown") return { title: "We could not check", line: `The connection dropped, or our server did not answer. ${next}` };
  if (!c.newest) {
    return {
      title: "Waiting for your website",
      line: `Paste the code on your website, open the page and scroll to the form. ${watching ? "This turns green by itself." : "Then check again."}`,
    };
  }
  const { host } = c.newest;
  const ago = seenAgo(c.newest, nowMs);
  const late = failed ? ` We could not check just now. ${next}` : "";
  if (c.state === "connected") return { title: host, line: `Your form loaded on this website ${ago}.${late}` };
  return {
    title: "Not seen for a while",
    line: `It was last on ${host}, ${ago}. Open the page to check that the form still shows.${late}`,
  };
}

// ── "It does not show up?" ──────────────────────────────────────────────────

export const HELP_QUESTION = "It does not show up?";

/** The origin of the forms host, from the link that the server built. */
export function formsOrigin(embed: Pick<FormEmbed, "hosted_url">): string {
  try {
    return new URL(embed.hosted_url).origin;
  } catch {
    return "";
  }
}

/** The one line for a web person: the site blocks frames or scripts (FX-31, FX-32). */
export function cspLine(embed: Pick<FormEmbed, "hosted_url">): string {
  const host = formsOrigin(embed);
  return `Please add this to the Content-Security-Policy of our website: script-src ${host}; frame-src ${host}`;
}

export type HelpItem = { title: string; text: string; copy?: string };

/** Why a form does not show, the most likely reason first. */
export function helpItems(embed: Pick<FormEmbed, "hosted_url">, allowed: readonly string[]): HelpItem[] {
  return [
    { title: "The page is not published yet.", text: "A preview can stay blank. Publish the page, then open it." },
    ...(allowed.length > 0
      ? [
          {
            title: "Your website is not on the list.",
            text: `Only ${allowed.join(", ")} may show this form. To add one, go to Edit, then "Where may the form show up?". www and the bare name are two websites.`,
          },
        ]
      : []),
    {
      title: "Your website blocks the form.",
      text: "Send this line to the person who looks after your website.",
      copy: cspLine(embed),
    },
    {
      title: "An ad blocker hides it.",
      text: "Try a different browser. If your visitors use ad blockers, use the iframe code under Other ways.",
    },
    {
      title: "A cookie banner holds it back.",
      text: "Accept the cookies and look again. The form sets no cookie, so it can show before a visitor accepts.",
    },
    {
      title: "The form shows, but this still says Waiting.",
      text: "Scroll down to the form, because it loads when you reach it. Your website must start with https://. Some websites and page builders hide their name from us. Your form still takes answers.",
    },
    {
      title: "This is green, but the page is not live yet.",
      text: "The preview of your website editor can count too. Open the published page to be sure.",
    },
  ];
}

// ── The watch ───────────────────────────────────────────────────────────────

/** The time between two reads while no website is there. */
export const WATCH_EVERY_MS = 15_000;
/** The time between two reads once it is green: a second website, and how long ago. */
export const WATCH_SLOW_MS = 60_000;
/** How long one watch reads, of a tab in view. A hidden tab reads nothing and counts nothing. */
export const WATCH_FOR_MS = 10 * 60_000;

type Doc = Pick<Document, "visibilityState" | "addEventListener" | "removeEventListener">;

/**
 * Read now, and then every 15 seconds while the tab is in view. `read` answers
 * true when the form is green, and then it reads once a minute. After 10 minutes
 * in view it stops and calls `onEnd`. A tab that comes back reads at once, because
 * a person pastes the code in another tab.
 * Returns the cleanup. `lib/liveRefresh.ts` has the same shape.
 */
export function watchSeen(
  read: () => Promise<boolean>,
  onEnd: () => void,
  opts: { doc?: Doc; clock?: () => number } = {},
): () => void {
  const doc = opts.doc ?? document;
  const clock = opts.clock ?? Date.now;
  let left = WATCH_FOR_MS;
  let pace = WATCH_EVERY_MS;
  let last = -Infinity;
  let timer: ReturnType<typeof setTimeout> | null = null;
  let reading = false;
  let stopped = false;

  const visible = () => doc.visibilityState === "visible";
  const wait = (ms: number) => {
    if (timer) clearTimeout(timer);
    timer = setTimeout(tick, ms);
  };
  function stop() {
    stopped = true;
    if (timer) clearTimeout(timer);
    doc.removeEventListener("visibilitychange", onVisible);
  }
  async function tick() {
    if (stopped || reading || !visible()) return;
    reading = true;
    last = clock();
    // A read that fails is no news. The next one tries again.
    pace = (await read().catch(() => false)) ? WATCH_SLOW_MS : WATCH_EVERY_MS;
    reading = false;
    if (stopped) return;
    left -= pace;
    if (left <= 0) {
      stop();
      return onEnd();
    }
    wait(pace);
  }
  function onVisible() {
    if (!stopped && !reading && visible()) wait(Math.max(0, last + pace - clock()));
  }

  doc.addEventListener("visibilitychange", onVisible);
  void tick();
  return stop;
}
