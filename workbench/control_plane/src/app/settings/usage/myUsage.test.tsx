/**
 * ORG-USAGE-3a fence: the page `/settings/usage` (`launch_surface.md` §12.8,
 * item (d), D273 point 4).
 *
 * - (d) The page draws the notice line, word for word. The test holds the
 *   line as its own literal, so a change of the constant turns it red.
 * - Each state of the own read draws its own body: the counts with the
 *   notice, a skeleton, an error with Try again, or "not on".
 * - The tiles draw the values that the gateway counted, with the words of
 *   the admin Usage tab, and "Not available" when the Console gave none.
 *
 * Mutations, each turns a case red:
 *   - change one word of `USAGE_NOTICE` -> "(d) draws the notice line".
 *   - draw the counts while the read failed -> "error: Try again".
 *   - draw the AI number as a zero when it is null -> "Not available".
 */
import { createElement, isValidElement, type ReactElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type { MyUsage, MyUsageState } from "@/lib/useMyUsage";

const read = vi.hoisted(() => ({
  state: "on" as string,
  usage: null as unknown,
}));

vi.mock("next/navigation", () => ({
  usePathname: () => "/settings/usage",
  useRouter: () => ({ push: () => {}, replace: () => {}, back: () => {} }),
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("@/lib/useMyUsage", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/useMyUsage")>()),
  useMyUsageRead: () => ({ state: read.state, usage: read.usage, refresh: () => {} }),
}));

import MyUsagePage from "./page";
import { MyUsageBody } from "./MyUsageBody";
import { USAGE_NOTICE, appsLine, myUsageTiles } from "./lib/myUsage";

/** The notice line of D273 point 4, typed here and not imported. */
const NOTICE = "Admins can see your usage counts, never your messages.";

const USAGE: MyUsage = {
  window: { start: "2026-12-07", end: "2026-12-13", days: 7, tz: "Asia/Kolkata" },
  row: {
    email: "asha@example.test",
    name: "Asha",
    status: "active",
    days_active: 3,
    questions: 12,
    credits: "4.5000",
    apps: ["chat", "projects"],
    last_active: "2026-12-12",
  },
  ai: { available: true },
};

const draw = (state: MyUsageState, usage: MyUsage | null = USAGE, onRetry = () => {}) =>
  renderToStaticMarkup(createElement(MyUsageBody, { state, usage, onRetry }));

/** Each element of a tree, so a test can find the Try again button and press it. */
function elements(node: ReactNode): ReactElement[] {
  if (Array.isArray(node)) return node.flatMap(elements);
  if (!isValidElement(node)) return [];
  const props = node.props as { children?: ReactNode };
  return [node, ...elements(props.children)];
}

describe("(d) the notice line", () => {
  it("draws the notice line on the page, word for word", () => {
    read.state = "on";
    read.usage = USAGE;
    const html = renderToStaticMarkup(createElement(MyUsagePage));
    expect(html).toContain(NOTICE);
    expect(html).toContain("Your usage");
    expect(USAGE_NOTICE).toBe(NOTICE);
  });

  it("draws the notice before the counts", () => {
    const html = draw("on");
    expect(html.indexOf(NOTICE)).toBeGreaterThan(-1);
    expect(html.indexOf(NOTICE)).toBeLessThan(html.indexOf("Days active"));
  });
});

describe("each state of the own read", () => {
  it("on: the five tiles, the window and the apps line", () => {
    const html = draw("on");
    for (const label of ["Days active", "Questions asked", "AI used", "Apps used", "Last active"]) {
      expect(html).toContain(label);
    }
    expect(html).toContain("of 7");
    expect(html).toContain("12");
    expect(html).toContain("Apps you used: Chat, Projects.");
    expect(html).toContain("India time");
    expect(html).not.toContain("Try again");
  });

  it("pending: a skeleton of the notice, the heading and the tiles, with words", () => {
    const html = draw("pending", null);
    expect(html).toContain('data-testid="my-usage-loading"');
    expect(html).toContain("Loading your usage counts");
    expect(html).not.toContain(NOTICE);
    // The heading and the box of the notice draw where the loaded page draws
    // them, so the tiles do not move when the counts arrive (fix round 1).
    expect(html).toContain("Your usage this week");
    expect(html).toContain("rounded-xl border border-border bg-card/40 p-4");
    const loaded = draw("on");
    const grid = "grid grid-cols-1 gap-3 sm:grid-cols-2 md:grid-cols-3";
    expect(html).toContain(grid);
    expect(loaded).toContain(grid);
  });

  it("error: what happened and Try again, never a count or the not-on line", () => {
    let retried = 0;
    const html = draw("error", null, () => (retried += 1));
    expect(html).toContain("Could not load your usage counts.");
    expect(html).toContain("Try again");
    expect(html).not.toContain("not on for your company");
    expect(html).not.toContain("Days active");
    const tree = MyUsageBody({ state: "error", usage: null, onRetry: () => (retried += 1) });
    const button = elements(tree).find(
      (el) => typeof (el.props as { onClick?: unknown }).onClick === "function",
    );
    (button!.props as { onClick: () => void }).onClick();
    expect(retried).toBe(1);
  });

  it("off: the not-on line, and no count", () => {
    const html = draw("off", null);
    expect(html).toContain("Your usage counts are not on for your company.");
    expect(html).not.toContain("Days active");
    expect(html).not.toContain(NOTICE);
  });

  it("signed-out (401) and inactive (403): their own words, never the not-on line", () => {
    const out = draw("signed-out", null);
    expect(out).toContain("Your session has ended. Sign in again to see your usage counts.");
    const inactive = draw("inactive", null);
    expect(inactive).toContain("Your account is not active in this company");
    expect(inactive).toContain("Ask an admin of your company.");
    for (const html of [out, inactive]) {
      expect(html).not.toContain("not on for your company");
      expect(html).not.toContain("Days active");
    }
  });
});

describe("the tiles draw what the gateway counted", () => {
  it("draws credits with their unit, and never a rupee value", () => {
    const tiles = myUsageTiles(USAGE);
    expect(tiles.map((t) => t.label)).toEqual([
      "Days active", "Questions asked", "AI used", "Apps used", "Last active",
    ]);
    const ai = tiles.find((t) => t.label === "AI used")!;
    expect(ai.unit).toBe("credits");
    expect(draw("on")).not.toMatch(/₹|rupee/i);
  });

  it("Not available: a credit that the Console did not give is not a zero", () => {
    const out = { ...USAGE, row: { ...USAGE.row, credits: null }, ai: { available: false } };
    const ai = myUsageTiles(out).find((t) => t.label === "AI used")!;
    expect(ai.value).toBe("Not available");
    expect(ai.unit).toBe("");
    expect(draw("on", out)).toContain("Not available");
  });

  it("says plainly that AI used can be more than 0 with 0 days active", () => {
    expect(draw("on")).toContain("So AI used can be more than 0 when Days");
  });

  it("says so when no app was used, and last active reads a day", () => {
    const idle = { ...USAGE, row: { ...USAGE.row, apps: [], days_active: 0, last_active: null } };
    expect(appsLine(idle)).toBe("You used no app in these 7 days.");
    const last = myUsageTiles(idle).find((t) => t.label === "Last active")!;
    expect(last.value).toBe("Not in 90 days");
  });
});
