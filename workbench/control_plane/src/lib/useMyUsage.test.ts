// ORG-USAGE-3a — the "Your usage" row of the account menu shows only on a 200
// of the check, and both reads fail closed (`launch_surface.md` §12.7).
//
// Mutations: read a 404 of the check as yes, and the check test fails. Ask
// the own read from the menu, and the "the menu asks the check" test fails.
// Map a 403 of the own read to "off", and the answers test fails.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import {
  MY_USAGE_STATUS_URL,
  MY_USAGE_URL,
  fetchMyUsage,
  fetchMyUsageOn,
  myUsageState,
  readMyUsage,
  type MyUsage,
} from "./useMyUsage";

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

const spy = (status = 200, body: unknown = BODY) => {
  const asked: string[] = [];
  const fn = (async (url: string) => {
    asked.push(url);
    return new Response(JSON.stringify(body), { status });
  }) as unknown as typeof fetch;
  return { asked, fn };
};

describe("fetchMyUsage, the own read of the page", () => {
  it("gives each answer its own kind: on, off (404), signed-out (401), inactive (403)", async () => {
    expect(await fetchMyUsage(answer(200))).toEqual({ kind: "on", usage: BODY });
    expect(await fetchMyUsage(answer(404, { detail: "Not Found" }))).toEqual({ kind: "off" });
    expect(await fetchMyUsage(answer(401, { detail: "x" }))).toEqual({ kind: "signed-out" });
    expect(await fetchMyUsage(answer(403, { detail: "x" }))).toEqual({ kind: "inactive" });
  });

  it("throws on a server fault or a wrong shape, so the cache keeps no wrong answer", async () => {
    await expect(fetchMyUsage(answer(502))).rejects.toThrow();
    await expect(fetchMyUsage(answer(200, { rows: [] }))).rejects.toThrow();
  });

  it("asks the own read with a literal path, and sends no query", async () => {
    const { asked, fn } = spy();
    await fetchMyUsage(fn);
    expect(asked).toEqual(["/api/me/usage"]);
    expect(MY_USAGE_URL).toBe("/api/me/usage");
  });
});

describe("fetchMyUsageOn, the check of the menu", () => {
  it("is true on a 200 only", async () => {
    expect(await fetchMyUsageOn(answer(200, { on: true }))).toBe(true);
    for (const status of [401, 403, 404]) {
      expect(await fetchMyUsageOn(answer(status, { detail: "x" }))).toBe(false);
    }
  });

  it("throws on a server fault, so the cache keeps no wrong yes", async () => {
    await expect(fetchMyUsageOn(answer(502, { detail: "x" }))).rejects.toThrow();
  });

  it("asks the check and never the own read", async () => {
    const { asked, fn } = spy(200, { on: true });
    await fetchMyUsageOn(fn);
    expect(asked).toEqual(["/api/me/usage/status"]);
    expect(MY_USAGE_STATUS_URL).toBe("/api/me/usage/status");
  });

  it("the menu hook asks the check, so a load of the shell reads no counts", () => {
    const src = readFileSync(fileURLToPath(new URL("./useMyUsage.ts", import.meta.url)), "utf8");
    const hook = src.slice(src.indexOf("export function useMyUsageEnabled"));
    expect(hook).toContain("fetchMyUsageOn()");
    expect(hook).not.toMatch(/fetchMyUsage\(\)/);
  });
});

describe("myUsageState", () => {
  it("takes the kind of the answer", () => {
    expect(myUsageState({ data: { kind: "on", usage: BODY }, loading: false, error: null })).toBe("on");
    expect(myUsageState({ data: { kind: "off" }, loading: false, error: null })).toBe("off");
    expect(myUsageState({ data: { kind: "signed-out" }, loading: false, error: null })).toBe("signed-out");
    expect(myUsageState({ data: { kind: "inactive" }, loading: false, error: null })).toBe("inactive");
    expect(myUsageState({ data: undefined, loading: true, error: null })).toBe("pending");
  });

  it("a fault is an error, also over an earlier answer", () => {
    expect(myUsageState({ data: { kind: "on", usage: BODY }, loading: false, error: "my usage 502" })).toBe("error");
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
