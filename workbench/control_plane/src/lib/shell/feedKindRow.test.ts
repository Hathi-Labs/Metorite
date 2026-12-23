/**
 * ORG-USAGE-4c: the row hints of a kind (`launch_surface.md` §12.8, owner
 * answer of 2026-12-23, option B).
 *
 * A `usage_week` row lets its meta line wrap in full, with no clamp, so no
 * part is lost on a narrow phone (fix round 1). It draws no time. Every other
 * kind keeps the one-line cut and its time.
 *
 * Mutations, each one red here:
 *   - drop `usage_week` from `FEED_KIND_ROWS`.
 *   - set `whyLines: 1` or `showTime: true` for `usage_week`.
 *   - draw `truncate` for every row in `FeedCard`.
 *   - draw `line-clamp-2` for an "all" row in `FeedCard`.
 *   - draw `whitespace-normal break-words` for every row in `FeedCard`.
 *   - remove the `showTime` check from `cardTime`.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { FEED_KIND_ROWS, cardTime, feedKindRow, readFeedAnswer } from "./feed";
import { FeedCard } from "./FeedCard";

const HREF = "/settings/organization?tab=usage&start=2026-12-14&end=2026-12-20";
const AT = "2026-12-21T09:30:00+00:00";

function wire(kind: string, extra: Record<string, unknown> = {}) {
  return {
    signal_id: `sig:${kind}`,
    app: kind === "usage_week" ? "organization" : "tasks",
    source: kind === "usage_week" ? "org_usage" : "tasks",
    kind,
    folded: [],
    group: "fyi",
    score: 23,
    title: `Title of ${kind}`,
    why: "393 credits (\u20b93,930.00) \u00b7 70 questions \u00b7 14 to 20 Dec.",
    at: AT,
    href: HREF,
    acts: [],
    ...extra,
  };
}

function drawRow(kind: string): string {
  const [card] = readFeedAnswer({ cards: [wire(kind)] }).cards;
  const now = new Date(AT).getTime() + 60_000;
  return renderToStaticMarkup(createElement(FeedCard, { card, nowMs: now, onAct: () => {}, layout: "row" }));
}

/** The class list of the meta line, the `<p>` that holds the why line. */
function metaClass(html: string): string {
  const m = html.match(/<p class="([^"]*)" data-feed-source="" data-feed-why-lines="(\w+)"/);
  expect(m, "the meta line of the row").not.toBeNull();
  return m![1];
}

describe("the row hints of a kind", () => {
  it("gives usage_week two lines and no time, and every other kind the defaults", () => {
    expect(FEED_KIND_ROWS.usage_week).toEqual({ whyLines: "all", showTime: false });
    expect(feedKindRow("usage_week")).toEqual({ whyLines: "all", showTime: false });
    expect(feedKindRow("overdue")).toEqual({ whyLines: 1, showTime: true });
    expect(feedKindRow("no_such_kind")).toEqual({ whyLines: 1, showTime: true });
  });

  it("gives no time for usage_week, and keeps the time of another kind", () => {
    const now = new Date(AT).getTime() + 60_000;
    expect(cardTime({ kind: "usage_week", at: AT }, now)).toBe("");
    expect(cardTime({ kind: "notification", at: AT }, now)).not.toBe("");
  });
});

describe("a usage_week row", () => {
  it("lets the meta line wrap in full, with no clamp and no cut, and draws no time", () => {
    const html = drawRow("usage_week");
    const cls = metaClass(html);
    expect(cls).toContain("whitespace-normal");
    expect(cls).toContain("break-words");
    expect(cls).not.toContain("line-clamp");
    expect(cls).not.toMatch(/(^| )truncate( |$)/);
    expect(html).toContain('data-feed-why-lines="all"');
    expect(html).toContain("14 to 20 Dec.");
    expect(html).not.toContain("data-feed-phone-time");
    expect(html).not.toContain("tabular-nums");
    expect(html).toContain("70 questions");
  });
});

describe("a row of another kind", () => {
  it("keeps the one-line cut and its time", () => {
    const html = drawRow("notification");
    const cls = metaClass(html);
    expect(cls).toMatch(/(^| )truncate( |$)/);
    expect(cls).not.toContain("line-clamp");
    expect(cls).not.toContain("whitespace-normal");
    expect(html).toContain('data-feed-why-lines="1"');
    expect(html).toContain("data-feed-phone-time");
    expect(html).toContain("tabular-nums");
  });
});
