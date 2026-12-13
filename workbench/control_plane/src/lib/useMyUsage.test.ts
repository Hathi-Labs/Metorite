// ORG-USAGE-3a — the "Your usage" row of the account menu shows only on a 200
// of the own read, and the read fails closed (`launch_surface.md` §12.7).
//
// Mutations: read a 404 as "on", and the first test fails. Keep a fault as a
// cached null, and the fault test fails.
import { describe, expect, it } from "vitest";

import { MY_USAGE_URL, fetchMyUsage, myUsageState, readMyUsage, type MyUsage } from "./useMyUsage";

const BODY: MyUsage = {
  window: { start: "2026-12-07", end: "2026-12-13", days: 7, tz: "Asia/Kolkata" },
  row: {
    email: "asha@example.test",
    name: "Asha",
    status: "active",
    days_active: 1,
    questions: 2,
    credits: null,
    apps: ["chat"],
    last_active: "2026-12-13",
  },
  ai: { available: false },
};

const answer = (status: number, body: unknown = BODY) =>
  (async () => new Response(JSON.stringify(body), { status })) as unknown as typeof fetch;

describe("fetchMyUsage", () => {
  it("gives the answer on a 200, and null off the flag (404), 401 or 403", async () => {
    expect(await fetchMyUsage(answer(200))).toEqual(BODY);
    for (const status of [401, 403, 404]) {
      expect(await fetchMyUsage(answer(status, { detail: "Not Found" }))).toBeNull();
    }
  });

  it("throws on a server fault or a wrong shape, so the cache keeps no wrong yes", async () => {
    await expect(fetchMyUsage(answer(502))).rejects.toThrow();
    await expect(fetchMyUsage(answer(200, { rows: [] }))).rejects.toThrow();
  });

  it("asks the own read with a literal path, and sends no query", async () => {
    let asked = "";
    const spy = (async (url: string) => {
      asked = url;
      return new Response(JSON.stringify(BODY), { status: 200 });
    }) as unknown as typeof fetch;
    await fetchMyUsage(spy);
    expect(asked).toBe("/api/me/usage");
    expect(MY_USAGE_URL).toBe("/api/me/usage");
  });
});

describe("myUsageState", () => {
  it("is on only with a parsed answer", () => {
    expect(myUsageState({ data: BODY, loading: false, error: null })).toBe("on");
    expect(myUsageState({ data: null, loading: false, error: null })).toBe("off");
    expect(myUsageState({ data: undefined, loading: true, error: null })).toBe("pending");
  });

  it("a fault is an error, also over an earlier answer", () => {
    expect(myUsageState({ data: BODY, loading: false, error: "my usage 502" })).toBe("error");
  });
});

describe("readMyUsage", () => {
  it("takes the row of the own read, and refuses a shape it cannot draw", () => {
    expect(readMyUsage(BODY)).toEqual(BODY);
    expect(readMyUsage(null)).toBeNull();
    expect(readMyUsage({ window: BODY.window, ai: BODY.ai })).toBeNull();
    expect(readMyUsage({ ...BODY, row: { ...BODY.row, apps: "chat" } })).toBeNull();
  });
});
