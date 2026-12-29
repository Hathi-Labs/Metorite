/**
 * SGN-7 (task 6620, `signin_and_joining.md` §3.2): each admin sees who waits for
 * a seat, in each state of the seat plane.
 */
import { createElement, isValidElement, type ReactElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("@/components/AccessProvider", () => ({
  useAccess: () => ({ access: { email: "a@example.com", capabilities: [] } }),
}));

import SeatWaitingNotice from "./SeatWaitingNotice";
import { SeatsView } from "./SeatsTab";
import { FIRST_LOAD, afterRead, seatData, type SeatPlane } from "./lib/seatPlane";
import {
  NOBODY_WAITS,
  WAITING_URL,
  fetchWaiting,
  readWaiting,
  waitingSince,
  waitingTitle,
  waitsFor,
  type SeatWaiting,
} from "./lib/seatWaiting";
import { seatBadge } from "./lib/seatTiers";

afterEach(() => vi.unstubAllGlobals());

const text = (html: string) => html.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim();
const PLANES = ["loading", "ready", "unconfigured", "restricted", "ambiguous", "error"] as const;

/** `n` people who wait. */
const waits = (n: number): SeatWaiting => ({
  count: n,
  since: new Map(Array.from({ length: n }, (_, i) => [`p${i}@example.com`, "2026-12-27T09:00:00Z"])),
});
const FOUNDER_LINE = "You cannot see which members hold a seat. The person who manages the seats of this organization can.";

const tab = (view: string | SeatPlane, waiting?: SeatWaiting, members: never[] = []) =>
  renderToStaticMarkup(
    createElement(SeatsView, {
      plane: (typeof view === "string" ? { view, data: null, stale: false } : view) as SeatPlane,
      said: null,
      members,
      loading: false,
      busy: "",
      zone: "UTC",
      canManage: true,
      onRetry: () => {},
      onDismiss: () => {},
      onWrite: () => {},
      waiting,
    }),
  );

// `restricted` is the 403 that most admins read. `unconfigured` is the 503.
describe.each(PLANES)("the Seat assignments tab with the seat plane %s", (view) => {
  it("shows the count, Add seats and Free a seat", () => {
    const html = tab(view, waits(2));
    const words = text(html);
    expect(words).toContain("2 people wait for a seat");
    expect(words).toContain("no seat on their plan was free");
    expect(words).toContain("remove a member who holds a seat on the same plan");
    // Only the 403 hides who holds a seat from this admin.
    expect(words.includes(FOUNDER_LINE)).toBe(view === "restricted");
    expect(html).toMatch(/<a[^>]*href="\/settings\/billing"[^>]*>Add seats<\/a>/);
    expect(html).toMatch(/<a[^>]*href="\/settings\/organization\?tab=members"[^>]*>Free a seat<\/a>/);
    // It comes first, and it does not name Suspend: that act frees no seat.
    expect(html.indexOf("data-seat-waiting-notice")).toBeLessThan(200);
    expect(words).not.toMatch(/suspend|\bbuy\b|purchase/i);
  });

  // The gateway answers zero with the flag off, so this is the page of today.
  it.each([["zero", NOBODY_WAITS], ["nothing", undefined]])("draws nothing more with %s waiting", (_name, who) => {
    expect(tab(view, who)).toBe(tab(view));
    expect(tab(view, who)).not.toContain("wait for a seat");
    expect(tab(view, who)).not.toContain(FOUNDER_LINE);
    expect(tab(view, who)).not.toContain("data-seat-waiting-notice");
  });
});

it("Free a seat opens the Members tab when the address already names it", () => {
  const open = vi.fn();
  const find = (node: ReactNode): ReactElement<{ onClick: () => void }> | null => {
    if (Array.isArray(node)) return node.reduce((hit, child) => hit ?? find(child), null);
    if (!isValidElement(node)) return null;
    const props = node.props as { children?: ReactNode };
    return props.children === "Free a seat" ? (node as ReactElement<{ onClick: () => void }>) : find(props.children);
  };
  find(SeatWaitingNotice({ count: 1, onOpenMembers: open }))!.props.onClick();
  expect(open).toHaveBeenCalledTimes(1);
});

it("counts in plain words", () => {
  expect(waitingTitle(1)).toBe("1 person waits for a seat");
  expect(waitingTitle(2)).toBe("2 people wait for a seat");
});

describe("the badge of a row on the Seat assignments tab", () => {
  const row = (...seats: string[]) => ({ email: "a@b.c", displayName: "A", status: "invited", seats }) as never;
  const TIERS = [
    { plan_slug: "core", display_name: "Standard", rank: 1 },
    { plan_slug: "pro", display_name: "Pro", rank: 2 },
  ];
  it.each([[[]], [TIERS]])("says that the person waits, until a seat is assigned (%#)", (tiers) => {
    expect(seatBadge(row(), tiers, true)).toBe("Waits for a seat");
    expect(seatBadge(row(), tiers)).toBe("Unassigned");
    expect(seatBadge(row("core"), tiers, true)).toBe(seatBadge(row("core"), tiers));
  });
});

it("marks the row of the person who waits, and no other row", () => {
  const person = (email: string, display_name: string) =>
    ({ id: email, email, display_name, status: "invited", roles: [], groups: [], overrides: [] }) as never;
  const plan = { plan_slug: "core", purchased: 5, assigned: 5, available: 0, oversubscribed: false };
  const plane = afterRead(FIRST_LOAD, { state: "ready", data: seatData({ plans: [plan], members: [] }, 0) });
  const html = tab(plane, waits(1), [person("p0@example.com", "Pia"), person("kim@example.com", "Kim")]);
  const [pia, kim] = html.split("data-seat-row=").slice(1).map(text);
  expect(pia).toContain("Waits for a seat");
  expect(pia).not.toContain("Unassigned");
  expect(kim).toContain("Unassigned");
  expect(kim).not.toContain("Waits for a seat");
});

describe("the read", () => {
  it("takes the addresses, and matches a member in any case", () => {
    const got = readWaiting({
      count: 2,
      people: [{ email: "Dana@Example.com", waiting_since: "2026-12-27T09:00:00Z" }, { email: "lee@example.com" }],
    })!;
    expect(got.count).toBe(2);
    expect(waitsFor(got, "dana@example.com")).toBe(true);
    expect(waitsFor(got, "kim@example.com")).toBe(false);
    expect(waitsFor(NOBODY_WAITS, "dana@example.com")).toBe(false);
    expect(waitingSince(got, "DANA@example.com")).toBe("2026-12-27T09:00:00Z");
    expect(waitingSince(got, "lee@example.com")).toBe("");
  });

  it.each([null, undefined, "x", {}, { count: 3 }, { people: "x" }])("is null for the shape %j", (body) => {
    expect(readWaiting(body)).toBeNull();
  });

  it("asks one route, and a refusal or an outage gives null and never throws", async () => {
    const calls: string[] = [];
    const answer = (make: () => Promise<Response>) =>
      vi.stubGlobal("fetch", (url: string) => {
        calls.push(url);
        return make();
      });
    answer(async () => new Response(JSON.stringify({ count: 1, people: [{ email: "a@b.c" }] })));
    expect((await fetchWaiting())?.count).toBe(1);
    for (const status of [403, 404, 503]) {
      answer(async () => new Response("{}", { status }));
      expect(await fetchWaiting()).toBeNull();
    }
    answer(async () => new Response("<html>"));
    expect(await fetchWaiting()).toBeNull();
    answer(async () => {
      throw new TypeError("offline");
    });
    expect(await fetchWaiting()).toBeNull();
    expect(new Set(calls)).toEqual(new Set([WAITING_URL]));
  });
});
