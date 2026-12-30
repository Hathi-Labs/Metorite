/**
 * The needs feed in the browser (`navigation_shell.md` §7.2, NS-3).
 *
 * Three claims:
 *
 *   1. A feed with a missing or odd field reads as empty, never as a throw.
 *   2. Each one-click act runs through its OWNING app's code. A done is the
 *      My Tasks store's gesture (`markDoneFromHome`), so the subtask question
 *      and the store's Undo come with it. A read goes through the Projects
 *      bell's route. The shell adds no write route.
 *   3. The feed's key is in the Projects cache family, so each Projects
 *      write makes it read again.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

const markDoneFromHome = vi.fn(async (id: string) => (id === "parent" ? "kept" : "done"));
vi.mock("@/app/tasks/lib/completeFromHome", () => ({
  markDoneFromHome: (id: string) => markDoneFromHome(id),
}));

import { PROJECTS_CACHE } from "@/app/projects/lib/api";

import {
  CARRIER_WAIT_MS,
  KIND_ORDER,
  NEEDS_APP_HREF,
  NEEDS_CACHE,
  NEEDS_SOURCE_APP,
  NEEDS_SOURCE_KINDS,
  carryNeeds,
  countsByApp,
  fetchNeeds,
  floorApps,
  needsByHref,
  needsKey,
  readFeed,
  runAct,
  type NeedsFeed,
  type NeedsItem,
} from "./needs";

function rowLog() {
  const log: string[] = [];
  return {
    log,
    row: { hide: () => log.push("hide"), show: () => log.push("show"), fail: (m: string) => log.push(`fail:${m}`) },
  };
}

interface Call {
  method: string;
  url: string;
  body: unknown;
}

function stub(reply: unknown): { calls: Call[] } {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({
        method: (init?.method ?? "GET").toUpperCase(),
        url: String(input),
        body: init?.body ? JSON.parse(String(init.body)) : null,
      });
      return new Response(JSON.stringify(reply), { status: 200 });
    }),
  );
  return { calls };
}

afterEach(() => {
  vi.unstubAllGlobals();
  markDoneFromHome.mockClear();
});

const item = (extra: Partial<NeedsItem>): NeedsItem => ({
  id: "tasks:t1",
  app: "tasks",
  kind: "overdue",
  title: "Ship it",
  detail: null,
  href: "/projects?task=t1",
  at: null,
  act: "done",
  act_ref: "t1",
  ...extra,
});

describe("readFeed", () => {
  it("reads a missing field as empty", () => {
    expect(readFeed(undefined)).toEqual({ count: 0, total: 0, items: [], sources: {}, totals: {}, capped: [] });
    expect(readFeed({ items: "nope" })).toEqual({ count: 0, total: 0, items: [], sources: {}, totals: {}, capped: [] });
  });

  it("drops a row it cannot draw, and keeps the rest", () => {
    const feed = readFeed({
      count: 2,
      items: [item({}), { id: "x", kind: "something_new", title: "?", href: "/" }],
      sources: { tasks: "ok" },
    });
    expect(feed.items.map((i) => i.id)).toEqual(["tasks:t1"]);
    expect(feed.count).toBe(2);
    expect(feed.sources).toEqual({ tasks: "ok" });
  });

  it("reads `total`, the rows before the feed's cut, and falls back to `count`", () => {
    // NS-6: the bell's badge reads `total`, so a feed cut to 30 still says 47.
    expect(readFeed({ count: 1, total: 47, items: [item({})] }).total).toBe(47);
    // An older gateway sends no `total`.
    expect(readFeed({ count: 1, items: [item({})] }).total).toBe(1);
    // Never less than the rows sent.
    expect(readFeed({ count: 3, total: 1, items: [item({})] }).total).toBe(3);
  });

  it("keeps an approval row, the kind slice C adds", () => {
    const approval = item({
      id: "approvals:pa1",
      app: "approvals",
      kind: "approval",
      href: "/approvals",
      act: null,
      act_ref: null,
    });
    const feed = readFeed({ count: 1, items: [approval], sources: { approvals: "ok" } });
    expect(feed.items).toEqual([approval]);
    expect(feed.sources).toEqual({ approvals: "ok" });
  });

  it("puts the timers that end soon, then the approvals, right after the overdue rows", () => {
    expect(KIND_ORDER.slice(3, 15)).toEqual([
      "overdue", "timer_soon", "approval", "connection_ask", "connection_broken", "connection_attention",
      "server_down", "member_joined", "due_today", "notification", "form_record", "needs_reply",
    ]);
    expect(KIND_ORDER[14]).toBe("needs_reply");
  });

  // CRM-FORMS S8. Mutation: take `form_record` out of KIND_ORDER, and `isItem` drops the row while the bell
  // badge still counts it. The server sorts it after `notification` (`needs.py`).
  it("keeps a form row of CRM, after the notifications, and maps its source to CRM", () => {
    const form = item({
      id: "crm_forms:lead:l-1", app: "crm", kind: "form_record", title: "New lead from Contact us",
      detail: "Asha Rao", href: "/crm?tab=leads&lead=l-1", act: null, act_ref: null,
    });
    const feed = readFeed({ count: 1, items: [form], sources: { crm_forms: "ok" }, totals: { crm_forms: 1 } });
    expect(feed.items).toEqual([form]);
    expect(KIND_ORDER.indexOf("form_record")).toBe(KIND_ORDER.indexOf("notification") + 1);
    expect(NEEDS_SOURCE_APP.crm_forms).toBe("crm");
    expect(NEEDS_APP_HREF.crm).toBe("/crm");
    expect(countsByApp(feed, feed.items, false)).toEqual({ crm: 1 });
  });

  // LCJ-5. Mutation: take `connection_attention` out of KIND_ORDER, and `isItem` drops the row while the bell
  // badge still counts it. Its source is `integrations`, so it joins the count of the Integrations row.
  it("keeps a link row that needs an admin, after the broken rows, and counts it on Integrations", () => {
    const link = item({
      id: "integrations:link:tally-office:needs_pairing", app: "integrations", kind: "connection_attention",
      title: "Connect Tally again", detail: "The connection tally-office needs a new code from its computer.",
      href: "/integrations?view=connections&reconnect=tally-office", act: null, act_ref: null,
    });
    const feed = readFeed({ count: 1, total: 1, items: [link], sources: { integrations: "ok" }, totals: { integrations: 1 } });
    expect(feed.items).toEqual([link]);
    expect(KIND_ORDER.indexOf("connection_attention")).toBe(KIND_ORDER.indexOf("connection_broken") + 1);
    expect(NEEDS_SOURCE_KINDS.integrations).toContain("connection_attention");
  });

  // CSY-12. Mutation: take `server_down` out of KIND_ORDER, and `isItem` drops the row while the bell badge
  // still counts it. The server sorts it after `connection_attention` (`needs.py`). Its source `mcp_health`
  // is not in NEEDS_SOURCE_APP, so it never overwrites the count of the asks on the Integrations row.
  it("keeps a row of an MCP server that stopped answering, after the connection rows", () => {
    const down = item({
      id: "mcp_health:shop", app: "integrations", kind: "server_down",
      title: "Shop App is not answering the chat",
      detail: "The chat skips it for now, because it timed out in 3 turns in a row. Open it and run Test.",
      href: "/integrations?view=connections&server=shop", act: null, act_ref: null,
    });
    const feed = readFeed({
      count: 1, total: 1, items: [down], sources: { mcp_health: "ok" } as NeedsFeed["sources"],
      totals: { mcp_health: 1 } as NeedsFeed["totals"],
    });
    expect(feed.items).toEqual([down]);
    expect(KIND_ORDER.indexOf("server_down")).toBe(KIND_ORDER.indexOf("connection_attention") + 1);
    expect(Object.hasOwn(NEEDS_SOURCE_APP, "mcp_health")).toBe(false);
    expect(countsByApp(feed, feed.items, false)).toEqual({});
  });

  // SGN-4e. Mutation: take `member_joined` out of KIND_ORDER, and `isItem` drops the row while the bell badge
  // still counts it. The server sorts it after `server_down` (`needs.py`).
  it("keeps a row of a person who joined by domain, before the work of today, and counts it on no app", () => {
    const joined = item({
      id: "member_joined:u-1", app: "organization", kind: "member_joined", title: "arjun@acme.example",
      detail: "Nobody approved this join.",
      href: "/settings/members/arjun%40acme.example", act: null, act_ref: null,
    });
    const feed = readFeed({
      count: 1, total: 1, items: [joined], sources: { member_joins: "ok" } as NeedsFeed["sources"],
      totals: { member_joins: 1 } as NeedsFeed["totals"],
    });
    expect(feed.items).toEqual([joined]);
    expect(feed.total).toBe(feed.items.length);
    expect(KIND_ORDER.indexOf("member_joined")).toBe(KIND_ORDER.indexOf("server_down") + 1);
    expect(NEEDS_APP_HREF.organization).toBe("/settings/organization");
    expect(countsByApp(feed, feed.items, false)).toEqual({});
  });

  // WS-20 WA-C4b. The rows of `whatsapp_numbers` share the kind and the app of the `integrations` source.
  // Mutation: drop `isWhatsAppNumberRow` from `countsByApp`, and the Integrations count reads 2.
  it("shows a WhatsApp number that needs a new sign-in, and keeps it out of the Integrations count", () => {
    const number = item({
      id: "whatsapp:reauth:a1", app: "integrations", kind: "connection_attention",
      title: "Reconnect your WhatsApp number", detail: "Front desk: WhatsApp no longer accepts the sign-in.",
      href: "/whatsapp/numbers", act: null, act_ref: null,
    });
    const link = item({ ...number, id: "integrations:link:tally-office:needs_pairing" });
    const feed = readFeed({
      count: 2, total: 2, items: [link, number],
      sources: { integrations: "ok", whatsapp_numbers: "ok" } as NeedsFeed["sources"],
      totals: { integrations: 1, whatsapp_numbers: 1 } as NeedsFeed["totals"],
    });
    expect(feed.items).toEqual([link, number]);
    expect(Object.hasOwn(NEEDS_SOURCE_APP, "whatsapp_numbers")).toBe(false);
    expect(countsByApp(feed, feed.items, false)).toEqual({ integrations: 1 });
  });

  // WS-STU I10a-2b. Mutation: take `connection_broken` out of KIND_ORDER, and `isItem` drops the row while
  // the bell badge still counts it. The server sorts it after `connection_ask` (`needs.py`). Its source
  // is not in NEEDS_SOURCE_APP, so it never overwrites the count of the asks on the Integrations row.
  it("keeps a broken connection row, after the asks, and keeps its source out of the app counts", () => {
    const broken = item({
      id: "studio_connections:broken:zoho", app: "integrations", kind: "connection_broken",
      title: "Reconnect Zoho CRM", detail: "An app needs this connection, and it stopped working.",
      href: "/crm", act: null, act_ref: null,
    });
    const feed = readFeed({
      count: 1, total: 1, items: [broken], sources: { studio_connections: "ok" } as NeedsFeed["sources"],
      totals: { studio_connections: 1 } as NeedsFeed["totals"],
    });
    expect(feed.items).toEqual([broken]);
    expect(KIND_ORDER.indexOf("connection_broken")).toBe(KIND_ORDER.indexOf("connection_ask") + 1);
    expect(Object.hasOwn(NEEDS_SOURCE_APP, "studio_connections")).toBe(false);
    expect(countsByApp(feed, feed.items, false)).toEqual({});
  });

  // STU-E9c-1. Mutation: take `timer_soon` out of KIND_ORDER, and `isItem` drops the row while the bell
  // badge still counts it (P1 of the lost first build). The server sorts it after `overdue` (`needs.py`).
  it("keeps a timer row of Studio, right after the overdue rows", () => {
    const timer = item({
      id: "studio-timer:p-1:claim:sla:r-1", app: "studio", kind: "timer_soon", title: "Claim 7",
      detail: "Its timer ends soon", href: "/studio/package-preview?pkg=p-1&ro=claim&rec=r-1",
      act: null, act_ref: null,
    });
    const feed = readFeed({ count: 1, total: 1, items: [timer], sources: { studio_timers: "ok" } as NeedsFeed["sources"] });
    expect(feed.items).toEqual([timer]);
    expect(feed.total).toBe(feed.items.length);
    expect(KIND_ORDER.indexOf("timer_soon")).toBe(KIND_ORDER.indexOf("overdue") + 1);
    expect(NEEDS_APP_HREF.studio).toBe("/studio");
  });

  // WS-STU I8b-2. Mutation: take `connection_ask` out of KIND_ORDER, and `isItem` drops the row while the
  // bell badge still counts it (trap 1 of I8b-1b). The server sorts it after `approval` (`needs.py`).
  it("keeps a connection ask row, after the approvals, and maps its app to Integrations", () => {
    const ask = item({
      id: "integrations:ask:zoho", app: "integrations", kind: "connection_ask", title: "Connect Zoho CRM",
      detail: "1 member asked for this connection.", href: "/crm", act: null, act_ref: null,
    });
    const feed = readFeed({ count: 1, items: [ask], sources: { integrations: "ok" }, totals: { integrations: 1 } });
    expect(feed.items).toEqual([ask]);
    expect(KIND_ORDER.indexOf("connection_ask")).toBe(KIND_ORDER.indexOf("approval") + 1);
    expect(NEEDS_SOURCE_APP.integrations).toBe("integrations");
    expect(NEEDS_APP_HREF.integrations).toBe("/integrations");
    expect(countsByApp(feed, feed.items, false)).toEqual({ integrations: 1 });
  });

  // AO-2. Mutation: take `provider_alert` out of KIND_ORDER, and `isItem`
  // drops the row, so the operator's admin sees no vendor alert in the bell.
  it("keeps an AI vendor alert row, right after the fired reminders", () => {
    expect(KIND_ORDER[2]).toBe("provider_alert");
    const alert = item({
      id: "providers:anthropic",
      app: "providers" as NeedsItem["app"],
      kind: "provider_alert",
      title: "Anthropic is out of credit.",
      href: "https://operator.metorite.com/providers",
      act: null,
      act_ref: null,
    });
    const feed = readFeed({ count: 1, items: [alert], sources: { providers: "ok" } as NeedsFeed["sources"] });
    expect(feed.items).toEqual([alert]);
  });

  // WS-66 RM-2b. Mutation: take a reminder kind out of KIND_ORDER and the bell
  // row below is dropped by `isItem`, so this fails.
  it("puts the fired reminder kinds first, the unconfirmed last, and keeps a reminder row", () => {
    expect(KIND_ORDER.slice(0, 2)).toEqual(["reminder_due", "reminder_check"]);
    expect(KIND_ORDER.at(-1)).toBe("reminder_unconfirmed");
    const due = item({
      id: "reminders:r1",
      app: "calendar",
      kind: "reminder_due",
      href: "/chat?do=new-chat&reminder=r1",
      act: null,
      act_ref: null,
    });
    const feed = readFeed({ count: 1, items: [due], sources: { reminders: "ok" }, totals: { reminders: 1 } });
    expect(feed.items).toEqual([due]);
    expect(NEEDS_APP_HREF.calendar).toBe("/calendar");
  });

  // Owner, 2026-11-03: the reminders that need the member count on the
  // Calendar row. Mutation: hold `reminders` out of `countsByApp` again, and
  // the first two assertions fail.
  it("counts the reminders that need the member on the Calendar row", () => {
    const due = item({ id: "reminders:r1", app: "calendar", kind: "reminder_due", act: null, act_ref: null });
    const feed = readFeed({ count: 1, items: [due], sources: { reminders: "ok" }, totals: { reminders: 4 } });
    expect(countsByApp(feed, feed.items, false)).toEqual({ calendar: 4 });
    expect(needsByHref(countsByApp(feed, feed.items, false))).toEqual({ "/calendar": 4 });
  });

  it("marks a capped reminders count as a floor, and a failed source as no count", () => {
    const due = item({ id: "reminders:r1", app: "calendar", kind: "reminder_due", act: null, act_ref: null });
    const capped = readFeed({ count: 1, items: [due], sources: { reminders: "ok" }, totals: { reminders: 15 }, capped: ["reminders"] });
    expect([...floorApps(capped, false)]).toEqual(["calendar"]);
    const failed = readFeed({ count: 0, items: [], sources: { reminders: "failed" }, totals: {} });
    expect(countsByApp(failed, failed.items, false)).toEqual({});
    expect(floorApps(failed, false).size).toBe(0);
  });

  it("maps every source id to its app in ONE place, and the sidebar still counts by source", () => {
    expect(NEEDS_SOURCE_APP.reminders).toBe("calendar");
    const row = item({});
    const feed = readFeed({ count: 1, items: [row], sources: { tasks: "ok", reminders: "failed" }, totals: { tasks: 3 } });
    expect(countsByApp(feed, feed.items, false)).toEqual({ tasks: 3 });
  });
});

describe("runAct goes through the owning app", () => {
  it("hands a done to the My Tasks store's own gesture, and writes nothing itself", async () => {
    const { calls } = stub({});
    const r = rowLog();
    expect(await runAct(item({}), r.row)).toBe("done");
    expect(markDoneFromHome).toHaveBeenCalledWith("t1");
    expect(calls).toEqual([]);
  });

  it("passes on that the row was KEPT, when the store asked and nothing was done", async () => {
    stub({});
    expect(await runAct(item({ id: "tasks:parent", act_ref: "parent" }), rowLog().row)).toBe("kept");
  });

  it("marks a notification read through the Projects bell's route, and the row leaves", async () => {
    const { calls } = stub({ marked: 1 });
    const r = rowLog();
    const out = await runAct(
      item({ id: "projects:n1", app: "projects", kind: "notification", act: "read", act_ref: "n1" }),
      r.row,
    );
    expect(calls).toEqual([{ method: "POST", url: "/api/projects/notifications/read", body: { ids: ["n1"] } }]);
    expect(out).toBe("done");
    expect(r.log).toEqual(["hide"]);
    expect(markDoneFromHome).not.toHaveBeenCalled();
  });

  it("trusts act_refs only as a non-empty list of non-empty strings, else posts [act_ref]", async () => {
    // Fix round 2, F2. Each odd shape falls back to the row's own ref.
    const odd: unknown[] = [[], ["", "n1"], ["n2", 5], "n2", null, [null]];
    for (const refs of odd) {
      const { calls } = stub({ marked: 1 });
      const row = item({
        id: "projects:n9",
        app: "projects",
        kind: "notification",
        act: "read",
        act_ref: "n9",
        act_refs: refs as string[],
      });
      expect(await runAct(row, rowLog().row), JSON.stringify(refs)).toBe("done");
      expect(calls.map((c) => c.body), JSON.stringify(refs)).toEqual([{ ids: ["n9"] }]);
      vi.unstubAllGlobals();
    }
  });

  it("marks each note of a feed card's merged read in one post (my_day_feed.md §14.1a)", async () => {
    const { calls } = stub({ marked: 2 });
    const out = await runAct(
      item({ id: "projects:n2", app: "projects", kind: "notification", act: "read", act_ref: "n2", act_refs: ["n2", "n1"] }),
      rowLog().row,
    );
    expect(out).toBe("done");
    expect(calls).toEqual([{ method: "POST", url: "/api/projects/notifications/read", body: { ids: ["n2", "n1"] } }]);
  });

  it("brings a read row back with an error when the bell's route fails", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 500 })));
    const r = rowLog();
    const out = await runAct(
      item({ id: "projects:n1", app: "projects", kind: "notification", act: "read", act_ref: "n1" }),
      r.row,
    );
    expect(out).toBe("failed");
    expect(r.log).toEqual(["hide", "fail:Could not mark it read. Try again."]);
  });

  it("never approves from My Day: an approval row runs nothing", async () => {
    const { calls } = stub({});
    const r = rowLog();
    const approval = item({ id: "approvals:pa1", app: "approvals", kind: "approval", act: null, act_ref: null });
    expect(await runAct(approval, r.row)).toBeNull();
    expect(calls).toEqual([]);
    expect(r.log).toEqual([]);
  });

  it("does nothing for a row with no act", async () => {
    const { calls } = stub({});
    const r = rowLog();
    expect(await runAct(item({ act: null, act_ref: null }), r.row)).toBeNull();
    expect(calls).toEqual([]);
    expect(r.log).toEqual([]);
    expect(markDoneFromHome).not.toHaveBeenCalled();
  });

  it("never reads the notification list, which is the bell's (seams.test.ts)", async () => {
    const { readFileSync } = await import("node:fs");
    const src = readFileSync(new URL("./needs.ts", import.meta.url), "utf8");
    expect(src).not.toMatch(/notificationsApi\.list\(/);
    // And no second completion path: no lens write is named here.
    expect(src).not.toMatch(/lensCompleteItem|lensPatchItem|lensSetStatusId/);
  });
});

describe("the feed's cache key", () => {
  it("lives in the Projects family, so a Projects write reads it again", () => {
    expect(NEEDS_CACHE.startsWith(PROJECTS_CACHE)).toBe(true);
    expect(needsKey().startsWith(PROJECTS_CACHE)).toBe(true);
  });
});

/**
 * The carrier's limit (`my_day_feed.md` MD-2b, the third follow-up of MD-1b).
 * The feed route may take 8 seconds. A needs read waits 4 seconds at most on
 * the feed, then reads the needs route, so the bell never waits on a slow feed.
 *
 * Mutation, run by hand (2026-10-14): race the carrier with no limit, and
 * the first test fails.
 */
describe("the carrier's limit (MD-2b)", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("reads the needs route after 4 seconds on a feed that does not answer, and not before", async () => {
    vi.useFakeTimers();
    const { calls } = stub({ count: 0, items: [], sources: {} });
    const release = carryNeeds(() => new Promise<NeedsFeed | null>(() => {}));
    try {
      const read = fetchNeeds();
      await vi.advanceTimersByTimeAsync(CARRIER_WAIT_MS - 1);
      expect(calls).toEqual([]);
      await vi.advanceTimersByTimeAsync(1);
      await expect(read).resolves.toMatchObject({ count: 0 });
      expect(calls.map((c) => c.url)).toEqual(["/api/shell/needs?limit=30"]);
    } finally {
      release();
    }
    expect(CARRIER_WAIT_MS).toBe(4_000);
  });

  it("takes the carried view when the feed answers in time, with no second request", async () => {
    vi.useFakeTimers();
    const { calls } = stub({ count: 0, items: [], sources: {} });
    const view = readFeed({ count: 1, items: [item({})], sources: { tasks: "ok" } });
    const release = carryNeeds(
      () => new Promise<NeedsFeed | null>((resolve) => setTimeout(() => resolve(view), CARRIER_WAIT_MS - 500)),
    );
    try {
      const read = fetchNeeds();
      await vi.advanceTimersByTimeAsync(CARRIER_WAIT_MS);
      await expect(read).resolves.toBe(view);
    } finally {
      release();
    }
    expect(calls).toEqual([]);
  });

  it("reads the needs route at once when the carrier throws", async () => {
    const { calls } = stub({ count: 0, items: [], sources: {} });
    const release = carryNeeds(() => {
      throw new Error("no feed");
    });
    try {
      await fetchNeeds();
    } finally {
      release();
    }
    expect(calls.map((c) => c.url)).toEqual(["/api/shell/needs?limit=30"]);
  });
});
