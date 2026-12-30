/**
 * SGN-7 (task 6620): the page itself carries who waits for a seat, from the read
 * to the Seat assignments tab, its count and the row of the member.
 *
 * The real `OrganizationAdmin` runs on the small DOM, with a `fetch` of made-up
 * answers. Mutations (each was run, and each turned this file red):
 * M1. `waiting={NOBODY_WAITS}` on `SeatsTab`: "the Seat assignments tab".
 * M2. `waitsForSeat={false}` on `MemberRow`: "the row of the member".
 * M3. The answer is not stored: each case that shows a person who waits.
 * M4. The waiting read goes back into the `Promise.all` of the roster: "does not
 *     hold the members back".
 * M5. `|| !waitingSettled` dropped from the seat rows: "holds the seat rows".
 * M6. The limit of the hold dropped: "ends the hold".
 * M7. `byDomain` set to false on `MemberRow`: "marks a person who joined by domain" (SGN-4e).
 */
import { miniDocument } from "@/lib/testing/miniDom";

import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const h = vi.hoisted(() => ({ query: "" }));
vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(h.query),
  useRouter: () => ({ push() {}, replace() {}, refresh() {} }),
  usePathname: () => "/settings/organization",
}));
vi.mock("next/link", () => ({
  default: ({ href, children, className }: { href: string; children: React.ReactNode; className?: string }) =>
    createElement("a", { href, className }, children),
}));
vi.mock("@/components/AccessProvider", () => ({
  useAccess: () => ({ access: ACCESS, refresh: async () => {} }),
}));
vi.mock("@/components/ViewModeProvider", () => ({ useViewMode: () => ({ isMobile: false }) }));
vi.mock("@/components/AppTopBar", () => ({ AppTopBar: () => null }));
vi.mock("@/lib/shell/doJob", () => ({ ShellJob: () => null }));
// This one reads the address of the page as it loads, and the small DOM has none.
vi.mock("./EmailTab", () => ({ default: () => null }));
// It measures its width, and the small DOM has no layout.
vi.mock("@/components/ScrollStrip", () => ({
  default: ({ children }: { children: React.ReactNode }) => createElement("div", null, children),
}));
vi.mock("@/lib/shell/phoneBarEvent", () => ({ usePhoneBar: () => {} }));

import OrganizationAdmin from "./OrganizationAdmin";
import { WAITING_HOLD_MS, WAITING_URL } from "./lib/seatWaiting";

const ACCESS = { email: "admin@example.com", is_admin: true, capabilities: ["admin:members:read"] };
const member = (email: string, display_name: string, status = "active") => ({
  id: email, email, display_name, status, roles: ["member"], groups: [], overrides: [],
});
const ROSTER = [member("admin@example.com", "Ada Admin"), member("dana@example.com", "Dana Lee", "invited")];
const DANA = { count: 1, people: [{ email: "Dana@example.com", waiting_since: "2026-12-27T09:00:00Z" }] };

const JOINED = [
  { ...member("joe@example.com", "Joe In"), joined_by: "domain" },
  { ...member("kim@example.com", "Kim Waits", "invited"), joined_by: "domain" },
];

let root: Root;
let waitingReads: number;
/** `waiting` answers the read of who waits. The seat plane answers the 403 of most admins. */
async function open(waiting: () => Promise<Response>, query = "", seats?: object, more: object[] = []) {
  h.query = query;
  waitingReads = 0;
  vi.stubGlobal("fetch", async (url: string) => {
    if (url === WAITING_URL) {
      waitingReads += 1;
      return waiting();
    }
    if (url.startsWith("/api/admin/members/requests") || url === "/api/admin/roles") return Response.json([]);
    if (url.startsWith("/api/admin/members")) return Response.json([...ROSTER, ...more]);
    if (seats && url === "/api/org/seats") return Response.json(seats);
    return Response.json({ detail: "no" }, { status: 403 });
  });
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
  await act(async () => root.render(createElement(OrganizationAdmin)));
  await settle();
}
const settle = () => act(async () => { for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 0)); });
const words = () => miniDocument.body.textContent;
const control = (label: string) =>
  miniDocument.querySelectorAll("button").find((b) => b.textContent.startsWith(label))!;
const answers = () => Promise.resolve(Response.json(DANA));

beforeEach(() => void vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true));
afterEach(() => {
  act(() => root.unmount());
  vi.unstubAllGlobals();
});

it("marks the row of the member, with the time from which they wait", async () => {
  await open(answers);
  const day = new Date(DANA.people[0].waiting_since).toLocaleString(undefined, { month: "short", day: "numeric" });
  expect(words()).toContain(`waits for a seat since ${day}`);
  expect(words()).not.toContain("never signed in");
  expect(words().match(/waits for a seat/g)).toHaveLength(1);
});

it("marks a person who joined by domain, and nobody else (SGN-4e)", async () => {
  await open(async () => Response.json({ count: 0, people: [] }), "", undefined, JOINED);
  expect(words().match(/Joined by domain/g)).toHaveLength(2);
  // Nobody invited Kim, and Kim did sign in. Dana still waits for a first sign-in.
  expect(words().match(/not in yet/g)).toHaveLength(1);
  expect(words().match(/never signed in/g)).toHaveLength(1);
});

it("draws no mark with a gateway that sends none", async () => {
  await open(async () => Response.json({ count: 0, people: [] }));
  expect(words()).toContain("Dana Lee");
  expect(words()).not.toContain("Joined by domain");
});

it("gives the count to the tab and the notice to the Seat assignments tab", async () => {
  await open(answers, "tab=seats");
  expect(control("Seat assignments").textContent).toBe("Seat assignments1");
  expect(words()).toContain("1 person waits for a seat");
  expect(words()).toContain("You cannot see which members hold a seat. The person who manages the seats of this organization can.");
});

const SEATS = {
  plans: [{ plan_slug: "core", purchased: 1, assigned: 1, available: 0, oversubscribed: false }],
  members: [{ email: "admin@example.com", seats: ["core"] }],
};

it("holds the seat rows until the first waiting read, so the notice moves no row", async () => {
  let send: (r: Response) => void = () => {};
  await open(() => new Promise((done) => { send = done; }), "tab=seats", SEATS);
  expect(words()).toContain("Loading seats");
  expect(words()).not.toContain("Ada Admin");
  send(Response.json(DANA));
  await settle();
  expect(words()).toContain("1 person waits for a seat");
  expect(words()).toContain("Ada Admin");
});

it("ends the hold of the seat rows when the waiting read never answers", async () => {
  await open(() => new Promise(() => {}), "tab=seats", SEATS);
  expect(words()).toContain("Loading seats");
  await act(() => new Promise((r) => setTimeout(r, WAITING_HOLD_MS + 50)));
  expect(words()).toContain("Ada Admin");
});

it("draws the page of before when nobody waits", async () => {
  await open(async () => Response.json({ count: 0, people: [] }));
  expect(control("Seat assignments").textContent).toBe("Seat assignments");
  expect(words()).toContain("invited — never signed in");
  expect(words()).not.toContain("waits for a seat");
});

it("does not hold the members back when the read is slow, and shows the answer later", async () => {
  let send: (r: Response) => void = () => {};
  await open(() => new Promise((done) => { send = done; }));
  expect(words()).toContain("Dana Lee");
  expect(words()).not.toContain("Loading members");
  expect(words()).toContain("invited — never signed in");
  send(Response.json(DANA));
  await settle();
  expect(words()).toContain("waits for a seat since");
});

it.each([
  ["refuses", async () => Response.json({ detail: "no" }, { status: 503 })],
  ["throws", async () => { throw new TypeError("Failed to fetch"); }],
] as [string, () => Promise<Response>][])("shows the members when the read %s", async (_name, waiting) => {
  await open(waiting);
  expect(words()).toContain("Dana Lee");
  expect(words()).not.toMatch(/waits for a seat|Failed to/);
});

it("reads again at each load of the roster, and keeps the answer of the newest read", async () => {
  const sends: ((r: Response) => void)[] = [];
  await open(() => new Promise((done) => { sends.push(done); }));
  expect(waitingReads).toBe(1);
  // Activate writes, then loads the roster again.
  await act(async () => control("Activate").press());
  await settle();
  expect(waitingReads).toBe(2);
  sends[1](Response.json({ count: 0, people: [] }));
  await settle();
  sends[0](Response.json(DANA));
  await settle();
  expect(words()).not.toContain("waits for a seat");
});
