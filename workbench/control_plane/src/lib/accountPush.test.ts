/**
 * PUSH-ASK (task 4960): the push column of the account switcher. The rule of
 * each row, the read of `push-status`, and the save of a slot account. Each
 * case is written so the obvious wrong build fails it.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

const enablePush = vi.hoisted(() => vi.fn(async () => ({ ok: true }) as const));
vi.mock("@/lib/push", () => ({ enablePush }));
vi.mock("@/lib/accountSwitch", () => ({ otherAccountsStay: async () => true }));

import { fetchPushReach, pushRowOf, reachFor, saveForSlot, turnOnFor, type PushReach } from "@/lib/accountPush";

const ON: PushReach = { email: "asha@one.test", slot: null, interrupts: true, registered: false };

afterEach(() => {
  vi.unstubAllGlobals();
  enablePush.mockClear();
});

describe("pushRowOf", () => {
  it("an account with the flag and no row here shows Turn on", () => {
    expect(pushRowOf(ON, "supported", "default")).toBe("off");
    expect(pushRowOf(ON, "supported", "granted")).toBe("off");
  });
  it("an account with a row here and the permission shows on", () => {
    expect(pushRowOf({ ...ON, registered: true }, "supported", "granted")).toBe("on");
  });
  it("a row with no permission is not on: the browser drops the pushes", () => {
    expect(pushRowOf({ ...ON, registered: true }, "supported", "default")).toBe("off");
  });
  it("a refused permission shows blocked, with no button", () => {
    expect(pushRowOf(ON, "supported", "denied")).toBe("blocked");
  });
  it("the flag off, no answer, or a browser with no push draws no column", () => {
    expect(pushRowOf({ ...ON, interrupts: false }, "supported", "default")).toBe("hidden");
    expect(pushRowOf(undefined, "supported", "default")).toBe("hidden");
    expect(pushRowOf(ON, "ios-tab", "default")).toBe("hidden");
    expect(pushRowOf(ON, "unsupported", "default")).toBe("hidden");
    expect(pushRowOf(ON, "supported", "unsupported")).toBe("hidden");
  });
  it("reachFor matches the address with no regard to case or spaces", () => {
    expect(reachFor([ON], " Asha@One.test")).toBe(ON);
    expect(reachFor([ON], "ravi@two.test")).toBeUndefined();
    expect(reachFor(null, "asha@one.test")).toBeUndefined();
  });
});

describe("fetchPushReach", () => {
  it("posts this browser's endpoint and no identity, and keeps each good row", async () => {
    const fetchMock = vi.fn(async () =>
      Response.json({
        accounts: [
          { email: "asha@one.test", slot: null, interrupts: true, registered: true },
          { email: "ravi@two.test", slot: 2, interrupts: "yes", registered: 1 },
          { slot: 3 },
        ],
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    expect(await fetchPushReach("https://push.example/1")).toEqual([
      { email: "asha@one.test", slot: null, interrupts: true, registered: true },
      { email: "ravi@two.test", slot: 2, interrupts: false, registered: false },
    ]);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/accounts/push-status");
    expect(JSON.parse(String(init.body))).toEqual({ push_endpoint: "https://push.example/1" });
  });
  it("with no endpoint, sends an empty body", async () => {
    const fetchMock = vi.fn(async () => Response.json({ accounts: [] }));
    vi.stubGlobal("fetch", fetchMock);
    await fetchPushReach(null);
    expect(JSON.parse(String((fetchMock.mock.calls[0] as unknown as [string, RequestInit])[1].body))).toEqual({});
  });
  it("a refusal, a bad body or a fault reads null", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 404 })));
    expect(await fetchPushReach(null)).toBeNull();
    vi.stubGlobal("fetch", vi.fn(async () => Response.json({ enabled: false })));
    expect(await fetchPushReach(null)).toBeNull();
    vi.stubGlobal("fetch", vi.fn(async () => { throw new Error("down"); }));
    expect(await fetchPushReach(null)).toBeNull();
  });
});

describe("turnOnFor", () => {
  it("the active account saves as itself, through the default save", async () => {
    await turnOnFor(null);
    expect(enablePush).toHaveBeenCalledTimes(1);
    expect((enablePush.mock.calls[0] as unknown[])[1]).toBeUndefined();
  });
  it("an account in a slot saves through that slot, and names no address", async () => {
    const fetchMock = vi.fn(async () => Response.json({ ok: true }));
    vi.stubGlobal("fetch", fetchMock);
    await turnOnFor(2);
    const save = (enablePush.mock.calls[0] as unknown[])[1] as (b: Record<string, unknown>) => Promise<Response>;
    expect(typeof save).toBe("function");
    await save({ endpoint: "https://push.example/1", keys: { p256dh: "p", auth: "a" } });
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/accounts/push-enable");
    const body = JSON.parse(String(init.body));
    expect(body).toEqual({ slot: 2, subscription: { endpoint: "https://push.example/1", keys: { p256dh: "p", auth: "a" } } });
    expect(JSON.stringify(body)).not.toMatch(/email/);
  });
  it("saveForSlot names the slot it was given", async () => {
    const fetchMock = vi.fn(async () => Response.json({ ok: true }));
    vi.stubGlobal("fetch", fetchMock);
    await saveForSlot(3)({});
    expect(JSON.parse(String((fetchMock.mock.calls[0] as unknown as [string, RequestInit])[1].body)).slot).toBe(3);
  });
});
