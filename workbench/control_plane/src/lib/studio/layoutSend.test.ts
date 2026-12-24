/**
 * LOOK-4c-2 (task 5183). The send of the layout report. Node has no DOM, so a fake element and a
 * fake fetch stand in.
 *
 * Mutation 1: drop the `run.send` call in probeAndSend. "sends one PUT" turns red.
 * Mutation 2: take the hash from the first frame only (drop `hashes.size !== 1`). "a hash that
 *   changes during the run" turns red.
 * Mutation 3: drop `access === "owner" &&` in getPackage. "a viewer answer gives no draft hash" turns red.
 * Mutation 4: drop `!basedOn` in probeAndSend and the MANIFEST_HASH test of sendLayoutReport.
 *   "a missing hash sends nothing" turns red.
 * Mutation 5: retry on a refusal in sendLayoutReport. "one try for each refusal" turns red.
 * Mutation 6: move `run.onReport` after the send. "the report is set before the send" turns red.
 * Mutation 7: drop `capReport` from sendLayoutReport. "caps" turns red.
 * Mutation 8: drop the byte cap. "a body over 16 KiB" turns red.
 * Mutation 9: change one cap constant. "the caps are the caps of the gateway" turns red.
 * Mutation 10: let firstPagePackage take any key. "another page sends nothing" turns red.
 * Mutation 11: send from a frame (drop `window.top !== window`), or drop the span or its prop.
 *   "the component" turns red.
 * Mutation 12: give `hash: null` in the resolve of openFrame. "openFrame gives the hash" turns red.
 * Mutation 13: count `body.length` and not the bytes. "counts bytes, not characters" turns red.
 */
import { readFileSync } from "node:fs";
import { describe, expect, it, vi } from "vitest";

import { DRAFT_HASH_ATTR, frameHash, openFrame, probeAndSend, type ProbeRun } from "./layoutProbe";
import {
  capReport, MAX_EMPTY_STATES, MAX_FIRST_TEXT_CHARS, MAX_REPORT_BODY_BYTES, type LayoutReport, type Measure,
  type ViewportReport,
} from "./layoutReport";
import { getPackage, sendLayoutReport } from "./realDoor";

const PKG = "11111111-2222-3333-4444-555555555555";
const HASH = "a".repeat(64);
const OTHER = "b".repeat(64);
const HREF = `http://localhost:3101/studio/package-preview?pkg=${PKG}&layout_report=1`;

const root = () => ({
  tagName: "MAIN", attributes: [], childNodes: [], children: [], textContent: "",
}) as unknown as Element;
const MEASURE: Measure = { rect: () => ({ left: 0, right: 1 }), scrollWidth: () => 1, clientWidth: () => 1 };

const viewport = (empty = 0, text: string | null = "Hello."): ViewportReport => ({
  overflow_nodes: 0, scroll_x: false, scroll_x_outside_table: false, stat_tiles: 0,
  first_element: { kind: "text", text }, empty_states_probed: true,
  empty_states: Array.from({ length: empty }, (_, i) => ({ view_id: `v${i}`, sentences: 1, actions: 1 })),
});
const report = (empty = 0, text?: string): LayoutReport => ({ mobile_390: viewport(empty, text), desktop: viewport(empty, text) });

function fetchStub(status = 200) {
  const calls: { url: string; init?: RequestInit }[] = [];
  const impl = (async (url: string, init?: RequestInit) => {
    calls.push({ url, init });
    if (status === 0) throw new TypeError("network");
    return { ok: status >= 200 && status < 300, status, json: async () => ({}) };
  }) as unknown as typeof fetch;
  return { calls, impl };
}

/** Drive one run. `hashes` gives the hash of each frame, in order: 390 empty, 390, 1280 empty, 1280. */
async function drive(hashes: (string | null)[], over: Partial<ProbeRun> = {}, status = 200) {
  const net = fetchStub(status);
  const reports: LayoutReport[] = [];
  const errors: unknown[] = [];
  let n = 0;
  await probeAndSend({
    href: HREF,
    open: async () => ({ root: root(), dispose: () => {}, hash: hashes[n++] ?? null }),
    send: (p, h, r) => sendLayoutReport(p, h, r, net.impl),
    onReport: (r) => reports.push(r),
    onError: (e) => errors.push(e),
    alive: () => true,
    measure: MEASURE,
    ...over,
  });
  return { calls: net.calls, reports, errors };
}
const FOUR = [HASH, HASH, HASH, HASH];

describe("the send of the layout report", () => {
  it("sends one PUT of {based_on, report} with the hash of the frames", async () => {
    const { calls, reports } = await drive(FOUR);
    expect(calls).toHaveLength(1);
    expect(calls[0].url).toBe(`/api/studio/packages/${PKG}/layout-report`);
    expect(calls[0].init?.method).toBe("PUT");
    const body = JSON.parse(String(calls[0].init?.body));
    expect(Object.keys(body)).toEqual(["based_on", "report"]);
    expect(body.based_on).toBe(HASH);
    expect(body.report).toEqual(reports[0]);
  });

  it("a hash that changes during the run sends nothing", async () => {
    for (let i = 0; i < 4; i += 1) {
      const hashes = [...FOUR];
      hashes[i] = OTHER;
      const got = await drive(hashes);
      expect(got.calls).toEqual([]);
      expect(got.reports).toHaveLength(1);
    }
  });

  it("a missing hash sends nothing, and the report stays set", async () => {
    for (const hashes of [[null, null, null, null], [HASH, HASH, HASH, null], ["m1", "m1", "m1", "m1"]]) {
      const got = await drive(hashes);
      expect(got.calls).toEqual([]);
      expect(got.reports).toHaveLength(1);
    }
  });

  it("one try for each refusal and for a network error, and no error for the member", async () => {
    for (const status of [403, 404, 409, 413, 422, 503, 0]) {
      const got = await drive(FOUR, {}, status);
      expect(got.calls).toHaveLength(1);
      expect(got.reports).toHaveLength(1);
      expect(got.errors).toEqual([]);
    }
  });

  it("the report is set before the send", async () => {
    const order: string[] = [];
    await drive(FOUR, {
      onReport: () => order.push("report"),
      send: async () => { order.push("send"); throw new Error("x"); },
    });
    expect(order).toEqual(["report", "send"]);
  });

  it("a run that the page left sends nothing", async () => {
    expect((await drive(FOUR, { alive: () => false })).calls).toEqual([]);
  });

  it("a failed measure sends nothing", async () => {
    const got = await drive(FOUR, { open: async () => { throw new Error("The page did not settle."); } });
    expect(got.calls).toEqual([]);
    expect(got.errors).toHaveLength(1);
  });

  it("another page sends nothing", async () => {
    for (const extra of ["&page=home", "&floor=1", "&record=r1"]) {
      expect((await drive(FOUR, { href: HREF + extra })).calls).toEqual([]);
    }
    expect((await drive(FOUR, { href: `${HREF}&object=visit&scope=org` })).calls).toHaveLength(1);
  });

  it("reads the hash of a frame from the marked element", () => {
    const doc = (value: string | null) => ({
      querySelector: (s: string) => (s === `[${DRAFT_HASH_ATTR}]` && value !== null
        ? { getAttribute: () => value } : null),
    }) as unknown as Document;
    expect(frameHash(doc(HASH))).toBe(HASH);
    expect(frameHash(doc(null))).toBeNull();
  });
});

describe("openFrame", () => {
  it("openFrame gives the hash of the draft that the frame drew", async () => {
    const body = { textContent: "Plant 4 visit" };
    const doc = {
      querySelector: (s: string) => (s === `[${DRAFT_HASH_ATTR}]` ? { getAttribute: () => HASH }
        : s === "[data-page-scroller]" ? body : null),
    };
    const frame = { style: {}, setAttribute: () => {}, remove: () => {}, contentDocument: doc };
    vi.useFakeTimers();
    vi.stubGlobal("document", { createElement: () => frame, body: { appendChild: () => {} } });
    try {
      const opened = openFrame(390, false, HREF);
      await vi.advanceTimersByTimeAsync(2000);
      expect((await opened).hash).toBe(HASH);
    } finally {
      vi.unstubAllGlobals();
      vi.useRealTimers();
    }
  });
});

describe("the draft hash of getPackage", () => {
  const answer = (pkg: Record<string, unknown>) => (async () => ({
    ok: true, status: 200, json: async () => ({ package: { name: "Visits", manifest: {}, ...pkg }, objects: [] }),
  })) as unknown as typeof fetch;

  it("keeps the manifest_hash of the owner answer", async () => {
    expect((await getPackage(PKG, answer({ manifest_hash: HASH }))).draftHash).toBe(HASH);
  });

  it("a viewer answer gives no draft hash, and neither does a bad or a missing one", async () => {
    expect((await getPackage(PKG, answer({ manifest_hash: HASH, access: "viewer" }))).draftHash).toBeUndefined();
    expect((await getPackage(PKG, answer({ manifest_hash: "m1" }))).draftHash).toBeUndefined();
    expect((await getPackage(PKG, answer({}))).draftHash).toBeUndefined();
  });
});

describe("the caps", () => {
  it("keeps 40 empty states, and marks more as not probed", () => {
    expect(capReport(report(40)).desktop.empty_states).toHaveLength(40);
    const over = capReport(report(41));
    for (const v of [over.mobile_390, over.desktop]) {
      expect(v.empty_states).toEqual([]);
      expect(v.empty_states_probed).toBe(false);
    }
  });

  it("caps the first text by code points, in the body that goes out", async () => {
    const net = fetchStub();
    await sendLayoutReport(PKG, HASH, report(41, "\u{1F600}".repeat(400)), net.impl);
    const sent = JSON.parse(String(net.calls[0].init?.body)).report as LayoutReport;
    expect(Array.from(sent.desktop.first_element.text ?? "")).toHaveLength(MAX_FIRST_TEXT_CHARS);
    expect(sent.desktop.empty_states).toEqual([]);
  });

  it("a body over 16 KiB is not sent", async () => {
    const big = report(40);
    for (const v of [big.mobile_390, big.desktop]) v.empty_states.forEach((e) => { e.view_id = "v".repeat(300); });
    const net = fetchStub();
    expect(await sendLayoutReport(PKG, HASH, big, net.impl)).toBe("skipped");
    expect(net.calls).toEqual([]);
  });

  it("counts bytes, not characters, at the body cap", async () => {
    const wide = report(40);
    for (const v of [wide.mobile_390, wide.desktop]) v.empty_states.forEach((e) => { e.view_id = "\u00e9".repeat(100); });
    // The premise: under the cap in characters, and over it in bytes.
    const body = JSON.stringify({ based_on: HASH, report: wide });
    expect(body.length).toBeLessThan(MAX_REPORT_BODY_BYTES);
    expect(new TextEncoder().encode(body).length).toBeGreaterThan(MAX_REPORT_BODY_BYTES);
    const net = fetchStub();
    expect(await sendLayoutReport(PKG, HASH, wide, net.impl)).toBe("skipped");
    expect(net.calls).toEqual([]);
  });

  it("the caps are the caps of the gateway", () => {
    const py = readFileSync(
      new URL("../../../../../apps/services/gateway/gateway/studio/layout_reports.py", import.meta.url), "utf8",
    );
    expect(py).toContain(`MAX_REPORT_BODY_BYTES = ${MAX_REPORT_BODY_BYTES / 1024} * 1024`);
    expect(py).toContain(`MAX_EMPTY_STATES = ${MAX_EMPTY_STATES}\n`);
    expect(py).toContain(`MAX_FIRST_TEXT_CHARS = ${MAX_FIRST_TEXT_CHARS}\n`);
  });
});

describe("the component", () => {
  const read = (p: string) => readFileSync(new URL(p, import.meta.url), "utf8");

  it("runs the probe only at the top, and marks the draft hash on a hidden span", () => {
    const src = read("../../components/studio/LayoutProbe.tsx");
    expect(src).toContain("if (!on || window.top !== window) return;");
    expect(src).toContain("send: sendLayoutReport");
    expect(src).toContain("<span hidden {...{ [DRAFT_HASH_ATTR]: draftHash }} />");
    // The hash comes from the same read that the app frame draws.
    expect(read("../../app/studio/package-preview/page.tsx")).toContain("<LayoutProbe draftHash={detail.data.draftHash} />");
  });
});
