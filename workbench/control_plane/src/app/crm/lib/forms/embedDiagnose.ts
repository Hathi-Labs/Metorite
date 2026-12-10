// ── Is the form on a website? (CRM-M10-UX-5, task 5015) ────────────────────
//
// The server keeps the pages that loaded a live form (`seen_on`,
// `routes/crm/form_seen.py`). This file turns them into the three states of the
// Share tab, says in plain words why a form does not show up (FX-30 to FX-34,
// FX-41), and holds the watch that reads again while the tab is open.
//
// ⚠️ A page of `seen_on` is a claim of a browser, and anybody can send one. It
// is drawn as text only. No file makes a link of it.

import { accentForHue, type StatusAccent } from "@/lib/statusAccent";
import { agoLabel } from "../syncHealth";
import type { FormEmbed, SeenOn } from "./types";

/** A form that no page loaded for this long is "Not seen for a while". */
export const STALE_DAYS = 14;

export type ConnectionState = "waiting" | "connected" | "stale";

export type Connection = { state: ConnectionState; newest: SeenOn | null };

/** The state of a live form. The server gives the newest page first. */
export function connectionOf(seen: readonly SeenOn[] | undefined, nowMs: number): Connection {
  const newest = seen?.[0] ?? null;
  if (!newest) return { state: "waiting", newest: null };
  const days = (nowMs - new Date(newest.last_at).getTime()) / 86_400_000;
  return { state: days > STALE_DAYS ? "stale" : "connected", newest };
}

const CHIPS: Record<ConnectionState, { label: string; hue: "gray" | "green" | "amber" }> = {
  waiting: { label: "Waiting", hue: "gray" },
  connected: { label: "Connected", hue: "green" },
  stale: { label: "Not seen", hue: "amber" },
};

export function connectionChip(state: ConnectionState): { label: string; accent: StatusAccent } {
  return { label: CHIPS[state].label, accent: accentForHue(CHIPS[state].hue) };
}

/** A website and its page. With no path, the browser did not say which page. */
export const pageOf = (seen: Pick<SeenOn, "host" | "path">): string => `${seen.host}${seen.path === "/" ? "" : seen.path}`;

export const seenAgo = (seen: Pick<SeenOn, "last_at">, nowMs: number): string => agoLabel(seen.last_at, nowMs);

/** The title and the line of a state. */
export function connectionWords(c: Connection, nowMs: number, watching: boolean): { title: string; line: string } {
  if (c.state === "waiting" || !c.newest) {
    return {
      title: "Waiting for your website",
      line: watching
        ? "Paste the code on your website, then open the page. This turns green by itself."
        : "Paste the code on your website and open the page. Then check again.",
    };
  }
  const page = pageOf(c.newest);
  const ago = seenAgo(c.newest, nowMs);
  if (c.state === "connected") return { title: page, line: `Your form loaded on this ${c.newest.path ? "page" : "website"} ${ago}.` };
  return {
    title: "Not seen for a while",
    line: `It was last on ${page}, ${ago}. Open the page to check that the form still shows.`,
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
      text: "Your website must start with https://, and some websites hide their name from us. Your form still takes answers.",
    },
  ];
}

// ── The watch ───────────────────────────────────────────────────────────────

/** The time between two reads. */
export const WATCH_EVERY_MS = 15_000;
/** The most reads: 10 minutes of a tab in view. A hidden tab reads nothing and counts nothing. */
export const WATCH_READS = 40;

type Doc = Pick<Document, "visibilityState" | "addEventListener" | "removeEventListener">;

/**
 * Read now, and then every 15 seconds while the tab is in view, until `read`
 * answers true. After `WATCH_READS` reads it stops and calls `onEnd`. A tab that
 * comes back reads at once, because a person pastes the code in another tab.
 * Returns the cleanup. `lib/liveRefresh.ts` has the same shape.
 */
export function watchSeen(
  read: () => Promise<boolean>,
  onEnd: () => void,
  opts: { doc?: Doc; clock?: () => number } = {},
): () => void {
  const doc = opts.doc ?? document;
  const clock = opts.clock ?? Date.now;
  let left = WATCH_READS;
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
    left -= 1;
    last = clock();
    // A read that fails is no news. The next one tries again.
    const done = await read().catch(() => false);
    reading = false;
    if (stopped) return;
    if (done) return stop();
    if (left <= 0) {
      stop();
      return onEnd();
    }
    wait(WATCH_EVERY_MS);
  }
  function onVisible() {
    if (!stopped && !reading && visible()) wait(Math.max(0, last + WATCH_EVERY_MS - clock()));
  }

  doc.addEventListener("visibilitychange", onVisible);
  void tick();
  return stop;
}
