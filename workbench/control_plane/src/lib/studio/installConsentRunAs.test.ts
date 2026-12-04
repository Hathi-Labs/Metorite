/**
 * STU-B6c-3 fence: the consent of the named member (`installConsent.ts`).
 * Mutation 1: drop the `namedByOther` test in `load`. "a member who named self sees no line" turns red.
 * Mutation 2: send POST for a withdraw. "withdraw sends DELETE" turns red.
 * STU-B6c-3b. Mutation 3: drop `!w.declined` from `pendingWaits`. "a declined install gives no item"
 * turns red. Mutation 4: drop the `done` of `load`. "a page that loads after a consent" turns red.
 * Review R4. Mutation 5: read a 500 as no install. "a failed read says so" turns red.
 * Mutation 6: keep the error phase on a Retry. "Retry reads again" turns red.
 * STU-B6c-3c. Mutation 7: drop the `package` query of `readRunAsWaits`. "the page asks for its own app" turns
 * red. Mutation 8: show the full address in `runAsLine`. "one label" turns red.
 */
import { describe, expect, it, vi } from "vitest";

import {
  RUN_AS_READ_FAILED_LINE, type RunAsView, createRunAsFlow, parseRunAsWaits, pendingWaits, runAsConsentOn,
  readRunAsWaits, runAsLine, setterLabel,
} from "@/lib/studio/installConsent";

const row = (over: Record<string, unknown> = {}) =>
  ({ package_id: "p1", scope: "org", run_as: "m@x.io", set_by: "admin@x.io", consented: false, ...over });
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

describe("the consent of the named member", () => {
  it("is off unless the flag is 1", () => {
    expect(runAsConsentOn(undefined)).toBe(false);
    expect(runAsConsentOn("0")).toBe(false);
    expect(runAsConsentOn("1")).toBe(true);
  });

  it("gives one needs item for a member named by another, and none for self or a consent", () => {
    const waits = parseRunAsWaits({ items: [
      row(), row({ package_id: "p2", set_by: "m@x.io" }), row({ package_id: "p3", consented: true }), { bad: 1 },
    ] });
    expect(waits).toHaveLength(3);
    expect(pendingWaits(waits).map((w) => w.package_id)).toEqual(["p1"]);
  });

  it("a declined install gives no item, and an older gateway reads as not declined", () => {
    const waits = parseRunAsWaits({ items: [row({ declined: true }), row({ package_id: "p2" })] });
    expect(waits.map((w) => w.declined)).toEqual([true, false]);
    expect(pendingWaits(waits).map((w) => w.package_id)).toEqual(["p2"]);
  });

  it("a page that loads after a consent or a decline says so", async () => {
    for (const [over, done] of [[{ consented: true }, "consented"], [{ declined: true }, "declined"], [{}, null]] as const) {
      const f = vi.fn(async () => reply({ items: [row(over)] }));
      const flow = createRunAsFlow("p1", "org", { onChange: () => {}, fetchImpl: f as never });
      await flow.load();
      expect(flow.view().done).toBe(done);
    }
  });

  it("decline sends DELETE before a consent, and the item goes", async () => {
    const f = vi.fn(async (_u: string, init?: RequestInit) => (init ? reply({ ok: true }) : reply({ items: [row()] })));
    const done = vi.fn();
    const flow = createRunAsFlow("p1", "org", { onChange: () => {}, onDone: done, fetchImpl: f as never });
    await flow.load();
    await flow.withdraw();
    expect(f.mock.calls[1][1]?.method).toBe("DELETE");
    expect(flow.view().done).toBe("declined");
    expect(flow.view().wait?.declined).toBe(true);
    expect(done).toHaveBeenCalledTimes(1);
  });

  it("a failed read says so, and a switch that is off reads as no install", async () => {
    const f500 = vi.fn(async () => reply({ detail: "boom" }, 500));
    const flow = createRunAsFlow("p1", "org", { onChange: () => {}, fetchImpl: f500 as never });
    await flow.load();
    expect(flow.view().phase).toBe("error");
    expect(flow.view().problem).toBe(RUN_AS_READ_FAILED_LINE);
    const offline = vi.fn(async () => { throw new TypeError("network"); });
    const flow2 = createRunAsFlow("p1", "org", { onChange: () => {}, fetchImpl: offline as never });
    await flow2.load();
    expect(flow2.view().phase).toBe("error");
    const f404 = vi.fn(async () => reply({ detail: "Not found" }, 404));
    const flow3 = createRunAsFlow("p1", "org", { onChange: () => {}, fetchImpl: f404 as never });
    await flow3.load();
    expect(flow3.view().phase).toBe("hidden");
  });

  it("Retry reads again, and the line comes back", async () => {
    let n = 0;
    const f = vi.fn(async () => { n += 1; return n === 1 ? reply({}, 500) : reply({ items: [row()] }); });
    const flow = createRunAsFlow("p1", "org", { onChange: () => {}, fetchImpl: f as never });
    await flow.load();
    expect(flow.view().phase).toBe("error");
    await flow.load();
    expect(flow.view().phase).toBe("ready");
    expect(flow.view().problem).toBe(null);
    expect(f).toHaveBeenCalledTimes(2);
  });

  it("the page asks for its own app, so an install past the newest 50 is found (STU-B6c-3c)", async () => {
    const f = vi.fn(async (_u: string) => reply({ items: [row({ package_id: "p 1/x" })] }));
    await readRunAsWaits(f as never, "p 1/x");
    expect(f.mock.calls[0][0]).toBe("/api/studio/run-as/consent?package=p%201%2Fx");
    await readRunAsWaits(f as never);
    expect(f.mock.calls[1][0]).toBe("/api/studio/run-as/consent");
    const flow = createRunAsFlow("p1", "org", { onChange: () => {}, fetchImpl: f as never });
    await flow.load();
    expect(f.mock.calls[2][0]).toBe("/api/studio/run-as/consent?package=p1");
  });

  it("one label: the needs row and the line say the local part (STU-B6c-3c)", () => {
    expect(setterLabel("arjun@x.io")).toBe("arjun");
    expect(setterLabel("agent:mira")).toBe("mira");
    expect(setterLabel(null)).toBe("Somebody");
    expect(setterLabel("  ")).toBe("Somebody");
  });

  it("names who set the run_as in one line", () => {
    expect(runAsLine(parseRunAsWaits({ items: [row()] })[0])).toBe("admin named you to run this app as you.");
  });

  it("a member who named self sees no line", async () => {
    const f = vi.fn(async () => reply({ items: [row({ set_by: "m@x.io" })] }));
    const views: RunAsView[] = [];
    const flow = createRunAsFlow("p1", "org", { onChange: (v) => views.push(v), fetchImpl: f as never });
    await flow.load();
    expect(flow.view().phase).toBe("hidden");
  });

  it("consent sends POST with the scope, and the item goes", async () => {
    const calls: Array<[string, RequestInit | undefined]> = [];
    const f = vi.fn(async (url: string, init?: RequestInit) => {
      calls.push([url, init]);
      return init ? reply({ ok: true }) : reply({ items: [row()] });
    });
    const done = vi.fn();
    const flow = createRunAsFlow("p1", "org", { onChange: () => {}, onDone: done, fetchImpl: f as never });
    await flow.load();
    expect(flow.view().phase).toBe("ready");
    await flow.consent();
    expect(calls[1][0]).toBe("/api/studio/packages/p1/install/run-as/consent");
    expect(calls[1][1]?.method).toBe("POST");
    expect(JSON.parse(String(calls[1][1]?.body))).toEqual({ scope: "org" });
    expect(flow.view().done).toBe("consented");
    expect(flow.view().wait?.consented).toBe(true);
    expect(done).toHaveBeenCalledTimes(1);
  });

  it("withdraw sends DELETE, and a refusal keeps the line and says why", async () => {
    let n = 0;
    const f = vi.fn(async (_u: string, init?: RequestInit) => {
      if (!init) return reply({ items: [row({ consented: true })] });
      n += 1;
      return n === 1 ? reply({ detail: { code: "run_as_refused", message: "Not allowed." } }, 422) : reply({ ok: true });
    });
    const done = vi.fn();
    const flow = createRunAsFlow("p1", "org", { onChange: () => {}, onDone: done, fetchImpl: f as never });
    await flow.load();
    await flow.withdraw();
    expect(flow.view().problem).toBe("Not allowed.");
    expect(done).not.toHaveBeenCalled();
    await flow.withdraw();
    expect(f.mock.calls[2][1]?.method).toBe("DELETE");
    expect(flow.view().done).toBe("withdrawn");
    expect(flow.view().wait?.consented).toBe(false);
    expect(done).toHaveBeenCalledTimes(1);
  });
});
