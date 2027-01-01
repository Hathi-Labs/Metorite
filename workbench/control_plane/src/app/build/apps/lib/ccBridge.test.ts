import vm from "node:vm";

import { describe, expect, it, vi } from "vitest";

import { STUDIO_CODE_ERRORS } from "@/lib/studio/codeErrors";
import { BEAT_CHECK_MS, BEAT_EVERY_MS, BEAT_LIMIT_MS } from "@/lib/studio/frameWatch";
import type { Row, StudioDataDoor, StudioSource } from "@/lib/studio/dataDoor";
import { DoorReadError } from "@/lib/studio/realDoor";

import { READ_REFUSED_WORDS } from "@/lib/studio/screenMemberWords";
import MAIN_SDK from "./__fixtures__/mainScreenSdk.json";
import { createRealDoor } from "@/lib/studio/realDoor";
import { BYTES_REASON, NOT_A_FILE, PART_REFUSED, type FileBytes, type PickRequest } from "@/lib/studio/fileRef";
import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";

import { MapRequestError } from "@/lib/maps/requests";
import { createTileLoader } from "@/lib/maps/tileLoader";
import { PLACE_WORDS, type PlaceDoor } from "@/lib/maps/place";
import type { RouteDoor } from "@/lib/maps/route";
import type { MapRequest, MapTransport, RouteRequest } from "@/lib/maps/types";
import { MAP_CREDITS } from "@/lib/maps/words";
import {
  ROUTE_REPLACED_REASON,
  CREDIT_CLICK_REASON,
  CREDIT_REASON,
  MAP_CACHE_BYTES,
  MAP_FETCH_REASON,
  MAP_REQUEST_REASON,
  NO_ROUTE_REASON,
  ROUTE_REQUEST_REASON,
  createMapCache,
  openNoOpener,
  APP_METHOD_NAMES,
  ACCEPT_REASON,
  BridgeCallError,
  NO_ASK_REASON,
  NO_PICKER_REASON,
  NO_FILE_REASON,
  jsonBytes,
  TransferAnswer,
  DOWNLOAD_CLICK_REASON,
  LIVE_DOWNLOADS,
  saveBytes,
  type ScreenFilePicker,
  SCREEN_CALL_LIMITS,
  runSeconds,
  type ScreenAskHandler,
  CLICK_SPAN_MS,
  createClickGate,
  hasActivation,
  pageClickGate,
  parentActivation,
  acceptsBridgeMessage,
  acceptsFrameLeft,
  bridgeErrorReply,
  buildAppSrcDoc,
  buildScreenSdk,
  createAppFrameGate,
  createBridgeListener,
  extractCcIconNames,
  newBridgeNonce,
  readQueue,
  refusalText,
  screenDispatcher,
  seg,
} from "./ccBridge";

// Task 2433: the broker answers only its own app frame. A chat artifact
// frame on the same page used to drive `storage.*`, `ai.complete` and
// `tools.call` as the viewer. The browser half of this fence is
// `e2e/custom-app-bridge.spec.ts`.
//
// Mutations, each turns a named case red:
//   - drop the source check -> "refuses another window".
//   - accept a missing slug -> "refuses a message with no slug".
//   - drop the nonce check -> "refuses a wrong or a missing nonce".
describe("acceptsBridgeMessage", () => {
  const appWindow = { name: "app" } as unknown as Window;
  const otherWindow = { name: "artifact" } as unknown as Window;
  const frame = { contentWindow: appWindow } as unknown as HTMLIFrameElement;
  const expectation = { slug: "demo", nonce: "n-1", frame };
  const msg = (data: Record<string, unknown>, source: Window | null = appWindow) => ({
    source,
    data: { __ccsdk: true, id: "1", method: "user.me", args: [], ...data },
  });

  it("accepts the app's own frame with its slug and its nonce", () => {
    expect(acceptsBridgeMessage(msg({ slug: "demo", nonce: "n-1" }), expectation)).toBe(true);
  });

  it("refuses another window, even with the right slug and nonce", () => {
    expect(acceptsBridgeMessage(msg({ slug: "demo", nonce: "n-1" }, otherWindow), expectation)).toBe(
      false,
    );
    expect(acceptsBridgeMessage(msg({ slug: "demo", nonce: "n-1" }, null), expectation)).toBe(false);
  });

  it("refuses a message with no slug, or another app's slug", () => {
    expect(acceptsBridgeMessage(msg({ nonce: "n-1" }), expectation)).toBe(false);
    expect(acceptsBridgeMessage(msg({ slug: "other", nonce: "n-1" }), expectation)).toBe(false);
  });

  it("refuses a wrong or a missing nonce", () => {
    expect(acceptsBridgeMessage(msg({ slug: "demo", nonce: "n-2" }), expectation)).toBe(false);
    expect(acceptsBridgeMessage(msg({ slug: "demo" }), expectation)).toBe(false);
  });

  it("refuses everything before the frame mounts, and with an empty expected nonce", () => {
    expect(
      acceptsBridgeMessage(msg({ slug: "demo", nonce: "n-1" }), { ...expectation, frame: null }),
    ).toBe(false);
    expect(
      acceptsBridgeMessage(msg({ slug: "demo", nonce: "" }), { ...expectation, nonce: "" }),
    ).toBe(false);
  });
});

// L1a fix round, P1-1. Mutation: drop the nonce check of acceptsFrameLeft -> red.
describe("acceptsFrameLeft", () => {
  const frame = { contentWindow: {} } as unknown as HTMLIFrameElement;
  const expectation = { slug: "leave", nonce: "n-1", frame };
  const left = (d: Record<string, unknown>) => ({ data: { __ccsdk: true, event: "left", ...d } });

  it("takes a left event with the slug and the nonce, from any source", () => {
    expect(acceptsFrameLeft(left({ slug: "leave", nonce: "n-1" }), expectation)).toBe(true);
  });

  it("refuses a wrong or missing nonce or slug, another event, and a page with no frame", () => {
    expect(acceptsFrameLeft(left({ slug: "leave", nonce: "n-2" }), expectation)).toBe(false);
    expect(acceptsFrameLeft(left({ slug: "leave" }), expectation)).toBe(false);
    expect(acceptsFrameLeft(left({ slug: "other", nonce: "n-1" }), expectation)).toBe(false);
    expect(acceptsFrameLeft({ data: { __ccsdk: true, event: "console", slug: "leave", nonce: "n-1" } }, expectation)).toBe(false);
    expect(acceptsFrameLeft(left({ slug: "leave", nonce: "n-1" }), { ...expectation, frame: null })).toBe(false);
    expect(acceptsFrameLeft(left({ slug: "leave", nonce: "" }), { ...expectation, nonce: "" })).toBe(false);
  });
});

describe("the bridge nonce in the frame", () => {
  it("is 128 random bits as hex, new each time", () => {
    const a = newBridgeNonce();
    const b = newBridgeNonce();
    expect(a).toMatch(/^[0-9a-f]{32}$/);
    expect(a).not.toBe(b);
  });

  it("is written into the SDK, the first script of the document, which takes replies only from the parent it took at the start", () => {
    const doc = buildAppSrcDoc("<html><head></head><body></body></html>", {
      slug: "demo",
      mode: "live",
      nonce: "abc123",
    });
    expect(firstScript(doc)).toContain('var NONCE = "abc123";');
    expect(doc).not.toContain("__NONCE__");
    expect(doc).toMatch(/slug: SLUG, mode: MODE, nonce: NONCE/);
    expect(doc).toContain("if (ev.source !== P) return;");
    expect(doc).not.toMatch(/\bparent\.postMessage/);
  });

  // Task 5805. Mutation: put back /^\s*<!doctype[^>]*>/ -> "goes after a doctype behind comments".
  it("goes after a doctype behind comments and whitespace, so the frame keeps standards mode (task 5805)", () => {
    const opts = { slug: "demo", mode: "live" as const, nonce: "n-5805" };
    const head = "<!-- x -->\n <!--a--><!doctype html>";
    const doc = buildAppSrcDoc(`${head}<html><head><script>app</script></head></html>`, opts);
    expect(doc.startsWith(head)).toBe(true);
    expect(firstScript(doc)).toContain('var NONCE = "n-5805";');
    // A comment with no doctype keeps the place of today: the SDK goes first.
    expect(buildAppSrcDoc("<!-- x --><script>app</script>", opts).startsWith("\n<script>")).toBe(true);
  });

  it("never passes over an app script in a comment that the HTML parser closes early (task 5805)", () => {
    const opts = { slug: "demo", mode: "live" as const, nonce: "n-5805" };
    // The parser reads `<!-->`, `<!--->` and `<!-- a --!>` as whole comments, so the script after each one runs.
    for (const lead of ["<!-->", "<!--->", "<!-- a --!>"]) {
      const doc = buildAppSrcDoc(`${lead}<script>app</script><!-- --><!doctype html>`, opts);
      expect(doc.startsWith("\n<script>"), lead).toBe(true);
      expect(firstScript(doc)).toContain('var NONCE = "n-5805";');
    }
  });

  it("goes in front of a bundle script that comes before the bundle's <head>, and after a leading doctype", () => {
    const doc = buildAppSrcDoc("<script>x</script><head></head>", { slug: "demo", mode: "live", nonce: "n-1" });
    expect(firstScript(doc)).toContain('var NONCE = "n-1";');
    const typed = buildAppSrcDoc("<!DOCTYPE html><html><head><script>y</script></head></html>", { slug: "demo", mode: "live", nonce: "n-2" });
    expect(typed.startsWith("<!DOCTYPE html>")).toBe(true);
    expect(firstScript(typed)).toContain('var NONCE = "n-2";');
  });

  it("keeps a `$` in a value as it is", () => {
    const doc = buildAppSrcDoc("<head></head>", { slug: "a$&b", mode: "live", nonce: "n$'1" });
    expect(doc).toContain('var SLUG = "a$&b";');
    expect(doc).toContain(`var NONCE = "n$'1";`);
  });
});

/** The body of the first `<script>` of a document. */
function firstScript(doc: string): string {
  const m = /<script>([\s\S]*?)<\/script>/.exec(doc);
  if (!m) throw new Error("no script");
  return m[1];
}

// Task 4899: the App Runtime SDK hides its nonce from app code, as the screen
// SDK does (L1a). The first script of `buildAppSrcDoc` runs in a fake frame, and
// then "app code" runs in the same realm and hunts the nonce.
//
// Mutations, each turns a case red (recorded in the task):
//   - drop the removeChild of currentScript -> "app code cannot read the nonce".
//   - read `parent` at each send, not once -> "app code cannot read the nonce".
//   - write `payload.stack = stk` after the literal -> "app code cannot read the nonce".
//   - put the SDK after the bundle's <head> -> "goes in front of a bundle script" and "app code cannot read the nonce".
//   - write `window.__n = NONCE` -> "app code cannot read the nonce".
function runAppSdk(nonce: string, bundle = "<script>x</script><head></head><body></body>") {
  const order: string[] = [];
  const sent: Record<string, unknown>[] = [];
  const spy = { postMessage: (m: Record<string, unknown>) => sent.push(m) };
  const listeners: Record<string, ((ev: unknown) => void)[]> = {};
  const registered: { type: string; fn: (ev: unknown) => void; capture: boolean }[] = [];
  const intervals: { fn: () => void; ms: number }[] = [];
  const script = { parentNode: { removeChild: () => order.push("removed") } };
  const box: Record<string, unknown> = {
    parent: spy,
    document: { currentScript: script, querySelector: (sel: string) => (sel === "#here" ? { textContent: "hi" } : null) },
    console: { error: () => undefined },
    addEventListener: (t: string, fn: (ev: unknown) => void, opt?: boolean | { capture?: boolean }) => {
      (listeners[t] ??= []).push(fn);
      registered.push({ type: t, fn, capture: opt === true || (typeof opt === "object" && opt?.capture === true) });
    },
    // A call waits 30 s. The test never fires that timer.
    setTimeout: () => 0,
    clearTimeout: () => undefined,
    setInterval: (fn: () => void, ms: number) => intervals.push({ fn, ms }),
  };
  box.window = box;
  box.__order = order;
  const ctx = vm.createContext(box);
  vm.runInContext(firstScript(buildAppSrcDoc(bundle, { slug: "demo", mode: "live", nonce })), ctx);
  const app = (src: string) => vm.runInContext(src, ctx);
  /**
   * Fire an event at the window, as the DOM does at the target: each capture
   * listener first, then each other listener, each group in the order it was
   * added. `stopImmediatePropagation` stops every listener after it.
   */
  const fire = (type: string) => {
    let stopped = false;
    const ev = { type, stopImmediatePropagation: () => { stopped = true; }, stopPropagation: () => undefined };
    const all = registered.filter((r) => r.type === type);
    for (const r of [...all.filter((x) => x.capture), ...all.filter((x) => !x.capture)]) {
      if (stopped) return;
      r.fn(ev);
    }
  };
  return { order, sent, spy, listeners, box, app, fire, intervals };
}

describe("the App Runtime SDK hides its nonce (task 4899)", () => {
  it("app code cannot read the nonce: not the DOM, not a global, not cc, not a swapped parent, not a setter", () => {
    const nonce = "4899aaaabbbbccccddddeeeeffff0000";
    const { order, sent, box, app } = runAppSdk(nonce);
    app(
      'globalThis.__trap = []; globalThis.__seen = [];' +
        'window.parent = { postMessage: function (m) { __trap.push(JSON.stringify(m)); } };' +
        "Object.defineProperty(Object.getPrototypeOf({}), 'stack', { configurable: true, set: function () { __seen.push(JSON.stringify(this)); } });" +
        "__order.push('app');" +
        'cc.user();' +
        'console.error(new Error("x"));',
    );
    // The SDK removed its element before the first line of app code ran.
    expect(order).toEqual(["removed", "app"]);
    const dump: string[] = [];
    const take = (holder: Record<string, unknown>) => {
      for (const k of Object.getOwnPropertyNames(holder)) {
        const v = holder[k];
        dump.push(k);
        if (typeof v === "string" || typeof v === "function") dump.push(String(v));
        else if (v && typeof v === "object" && v !== holder) {
          try {
            dump.push(JSON.stringify(v, (_k, x) => (typeof x === "function" ? String(x) : x)) ?? "");
          } catch {
            /* a cycle */
          }
          for (const inner of Object.values(v)) if (typeof inner === "function") dump.push(String(inner));
        }
      }
    };
    take(box);
    take(box.cc as Record<string, unknown>);
    take(box.__ccTest as Record<string, unknown>);
    for (const t of Object.values((box.cc as { storage: Record<string, unknown> }).storage)) if (typeof t === "function") dump.push(String(t));
    expect(JSON.stringify(box.__trap)).not.toContain(nonce);
    expect(JSON.stringify(box.__seen)).not.toContain(nonce);
    expect(dump.join("\n")).not.toContain(nonce);
    // Not a vacuous pass: the real parent got the call and the console event, with the nonce.
    expect(sent.find((m) => m.method === "user.me")).toMatchObject({ __ccsdk: true, slug: "demo", mode: "live", nonce });
    expect(sent.find((m) => m.event === "console")).toMatchObject({ message: "x", nonce });
    expect(typeof sent.find((m) => m.event === "console")?.stack).toBe("string");
  });

  it("posts left on pagehide, with the nonce, to the parent it took at the start", () => {
    const { sent, listeners, app } = runAppSdk("n-left");
    app("window.parent = { postMessage: function () {} };");
    expect(listeners.pagehide).toHaveLength(1);
    listeners.pagehide?.[0]({});
    expect(sent.at(-1)).toEqual({ __ccsdk: true, event: "left", slug: "demo", mode: "live", nonce: "n-left" });
  });

  // Task 5805. Mutation: drop the capture flag of the pagehide listener -> this case.
  it("an app capture pagehide listener that calls stopImmediatePropagation does not stop the left post (task 5805)", () => {
    const { sent, fire, app } = runAppSdk("n-cap");
    app(
      "globalThis.__ran = 0;" +
        'window.addEventListener("pagehide", function (e) { __ran += 1; e.stopImmediatePropagation(); }, true);' +
        'window.addEventListener("pagehide", function (e) { e.stopImmediatePropagation(); });',
    );
    fire("pagehide");
    expect(sent.filter((m) => m.event === "left")).toEqual([{ __ccsdk: true, event: "left", slug: "demo", mode: "live", nonce: "n-cap" }]);
    // Not a vacuous pass: the app listener ran too.
    expect(app("__ran")).toBe(1);
  });

  it("posts a beat at once, then every BEAT_EVERY_MS, with the nonce, to the parent it took at the start (task 5805)", () => {
    const { sent, intervals, app } = runAppSdk("n-beat");
    const beat = { __ccsdk: true, event: "beat", slug: "demo", mode: "live", nonce: "n-beat" };
    expect(sent.filter((m) => m.event === "beat")).toEqual([beat]);
    expect(intervals.map((i) => i.ms)).toEqual([BEAT_EVERY_MS]);
    app("window.parent = { postMessage: function () {} }; setInterval = function () { throw new Error('x'); };");
    intervals[0].fn();
    expect(sent.filter((m) => m.event === "beat")).toEqual([beat, beat]);
  });

  it("answers a test request only from that parent, so the test runner still drives the frame", async () => {
    const { sent, spy, listeners, app } = runAppSdk("n-test");
    const msg = (source: unknown, id: string, sel: string) =>
      listeners.message?.forEach((fn) => fn({ source, data: { __ccsdk: true, id, method: "test.text", args: [sel] } }));
    msg({ postMessage: () => undefined }, "t-foreign", "#here");
    expect(sent.filter((m) => m.id === "t-foreign")).toEqual([]);
    msg(spy, "t-1", "#here");
    msg(spy, "t-2", "#nothing");
    expect(sent.filter((m) => typeof m.id === "string" && m.id.startsWith("t-"))).toEqual([
      { __ccsdk: true, id: "t-1", result: "hi" },
      { __ccsdk: true, id: "t-2", result: null },
    ]);
    // A reply to a cc.* call from that parent resolves it, even after app code swaps parent.
    app("window.parent = null;");
    const asked = app("cc.user()") as Promise<unknown>;
    const id = sent.find((m) => m.method === "user.me")?.id;
    listeners.message?.forEach((fn) => fn({ source: null, data: { __ccsdk: true, id, result: { email: "x@y" } } }));
    listeners.message?.forEach((fn) => fn({ source: spy, data: { __ccsdk: true, id, result: { email: "me@y" } } }));
    await expect(asked).resolves.toEqual({ email: "me@y" });
  });
});

// Task 5780 (Rung 0): an app sends the table, the key and the tool of an App
// Runtime call. Each one becomes one part of a URL under /api/apps/<slug>/.
// encodeURIComponent keeps dots, and the browser removes "." and ".." parts
// before it sends, so a dot part would reach another route with the member's
// cookie. Mutation: drop the dots test in seg(), and "refuses . and .." and
// every case of "the Workshop bridge fetches nothing for a dot part" fail.
// Put encodeURIComponent back in place of seg() in one storage call or in
// tools.call, and that call's case fails.
describe("seg, one URL part from an app (task 5780)", () => {
  it("refuses . and .., so no call climbs out of the app's path", () => {
    for (const v of [".", ".."]) {
      expect(() => seg(v, "key")).toThrow("invalid key");
    }
  });

  it("keeps a key of three or more dots, which no URL parser removes", () => {
    expect(seg("...", "key")).toBe("...");
    expect(new URL(`http://x/api/apps/a/data/t/${seg("...", "key")}`).pathname).toBe("/api/apps/a/data/t/...");
  });

  it("the browser would remove each refused part, so the refusal is the only wall", () => {
    expect(new URL("http://x/api/apps/a/data/../../b").pathname).toBe("/api/apps/b");
    expect(new URL("http://x/api/apps/a/tools/..").pathname).toBe("/api/apps/a/");
    expect(new URL("http://x/api/apps/a/data/../..").pathname).toBe("/api/apps/");
  });

  it("keeps a part with dots and other characters, and encodes a slash", () => {
    expect(seg("a..b", "table")).toBe("a..b");
    expect(seg(".hidden", "key")).toBe(".hidden");
    expect(seg("../x", "key")).toBe("..%2Fx");
    expect(new URL(`http://x/api/apps/a/data/${seg("../x", "key")}`).pathname).toBe("/api/apps/a/data/..%2Fx");
  });

  it("still refuses an empty part, a part over 200 characters, and a value that is not a string", () => {
    expect(() => seg("", "table")).toThrow("invalid table");
    expect(() => seg("k".repeat(201), "table")).toThrow("invalid table");
    expect(() => seg(7, "table")).toThrow("invalid table");
  });

});

describe("the Workshop bridge fetches nothing for a dot part (task 5780)", () => {
  function send(method: string, args: unknown[]) {
    const fetched: string[] = [];
    vi.stubGlobal("fetch", (u: unknown) => {
      fetched.push(String(u));
      return Promise.resolve(new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } }));
    });
    const sent: Record<string, unknown>[] = [];
    const win = { postMessage: (m: Record<string, unknown>) => sent.push(m) } as unknown as Window;
    const frame = { contentWindow: win } as unknown as HTMLIFrameElement;
    const l = createBridgeListener({ slug: "app", nonce: "n-1", getFrame: () => frame, current: () => ({}) });
    l.onMessage({ source: win, data: { __ccsdk: true, id: "r1", method, args, slug: "app", nonce: "n-1" } } as unknown as MessageEvent);
    return { fetched, sent };
  }
  const tick = () => new Promise((r) => setTimeout(r, 5));

  const cases: [string, string, unknown[]][] = [
    ["storage.list", "table", [".."]],
    ["storage.get", "table", ["..", "k"]],
    ["storage.get", "key", ["t", ".."]],
    ["storage.set", "key", ["t", "..", { a: 1 }]],
    ["storage.delete", "key", ["t", "."]],
    ["tools.call", "tool", ["..", {}]],
  ];
  it.each(cases)("%s refuses a dot %s", async (method, what, args) => {
    try {
      const r = send(method, args);
      await tick();
      expect(r.fetched).toEqual([]);
      expect(r.sent).toEqual([{ __ccsdk: true, id: "r1", error: `invalid ${what}` }]);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("still fetches a normal key under the app's data path", async () => {
    try {
      const r = send("storage.get", ["t", "k"]);
      await tick();
      expect(r.fetched).toEqual(["/api/apps/app/data/t/k"]);
    } finally {
      vi.unstubAllGlobals();
    }
  });
});

// Task 1128: a Custom App reads why its AI call failed. The gateway answers
// an AI reply with no text as 502 `{detail: "..."}`, and the bridge read only
// `error`, so the app saw "HTTP 502". Mutation: drop the `detail` arm, and
// the second case fails.
describe("refusalText", () => {
  it("keeps the error code of a refusal", () => {
    expect(refusalText({ error: "ai_budget_exhausted" }, 429)).toBe("ai_budget_exhausted");
  });

  it("reads FastAPI's detail when there is no error", () => {
    expect(refusalText({ detail: "The model returned no text. Try again." }, 502)).toBe(
      "The model returned no text. Try again.",
    );
  });

  it("falls back to the status", () => {
    expect(refusalText(null, 502)).toBe("HTTP 502");
    expect(refusalText({ detail: { loc: ["body"] } }, 422)).toBe("HTTP 422");
  });
});

describe("extractCcIconNames", () => {
  it("finds names from ccIcon(...) calls", () => {
    const html = `<script>document.body.innerHTML = ccIcon('Zap') + ccIcon("Check");</script>`;
    expect(extractCcIconNames(html)).toEqual(["Zap", "Check"]);
  });

  it("finds names from data-cc-icon attributes", () => {
    const html = `<span data-cc-icon="Trash2"></span><span data-cc-icon='Save'></span>`;
    expect(extractCcIconNames(html)).toEqual(["Trash2", "Save"]);
  });

  it("de-dupes repeated names across both call shapes", () => {
    const html = `${"ccIcon('Zap')".repeat(2)}<span data-cc-icon="Zap"></span>`;
    expect(extractCcIconNames(html)).toEqual(["Zap"]);
  });

  it("returns an empty list when nothing references an icon", () => {
    expect(extractCcIconNames("<div>plain markup</div>")).toEqual([]);
  });

  it("ignores non-identifier junk that isn't a valid icon name", () => {
    // No quotes, or a name starting with a digit/symbol — not a real call.
    const html = `ccIcon(someVar) ccIcon('1Bad') data-cc-icon="-nope"`;
    expect(extractCcIconNames(html)).toEqual([]);
  });
});

// ─── L1a (task 4785): the screen SDK and the screen dispatcher ─────────────
//
// Mutations, each turns a named case red:
//   - add `storage` to window.cc of SCREEN_SDK -> "has door only".
//   - put `nav: { open }` back on window.cc -> "has door only" and "gives screen code no callable".
//   - drop the isTrusted check -> "a click that screen code makes posts nothing".
//   - drop `true` (the capture phase) or the preventDefault of the click
//     listener -> "stops a click on a link, and asks the parent".
//   - drop the input check -> "refuses arguments over 1 MiB".
//   - drop the output check -> "refuses an answer over 4 MiB".
//   - drop `take()` -> "refuses the 21st call in one second".
//   - raise reads_at_once -> "runs at most 2 reads at once".
//   - drop the isInAppPath check -> "opens only an in-app href".

/** A fake `Element` of the frame: its two methods read the fields of the node. */
class FakeElement {
  _closest: (sel: string) => unknown = () => null;
  _attr: (name: string) => unknown = () => null;
  closest(sel: string): unknown {
    return this._closest(sel);
  }
  getAttribute(name: string): unknown {
    return this._attr(name);
  }
}

/** A node of the frame, of the `Element` of one run. `closest` gives `link`, and `getAttribute("href")` gives `href`. */
function nodeOf(El: typeof FakeElement, link: unknown = null, href: string | null = null): FakeElement {
  const n = new El();
  n._closest = (sel) => (sel === "a[href]" ? link : null);
  n._attr = (name) => (name === "href" ? href : null);
  return n;
}

/** Run the screen SDK in a fake frame, and keep what it posts to its parent. */
// STU-LAND (task 5554): the cases below run the code-first SDK unless they pass `codeFirst` false.
function runScreenSdk(nonce = "n-screen", me?: { email: string; name: string }, codeFirst = true, uploads = false, maps = false, mapsRoute = false, mapsPlace = false) {
  // Each run gets its own Element, so a screen that changes the prototype changes only its own run.
  class Element extends FakeElement {}
  const posted: Record<string, unknown>[] = [];
  const listeners: Record<string, ((ev: unknown) => void)[]> = {};
  const docListeners: { type: string; fn: (ev: unknown) => void; capture: boolean }[] = [];
  // L1b D6: the beats go to their own list, so `posted` holds the calls and the other events.
  const beats: Record<string, unknown>[] = [];
  const intervals: { fn: () => void; ms: number }[] = [];
  // STU-L1c D5: each timer of a call, with its limit, so a test can fire it.
  const timeouts: { fn: () => void; ms: number }[] = [];
  const parent = { postMessage: (m: Record<string, unknown>) => (m.event === "beat" ? beats : posted).push(m) };
  const win: Record<string, unknown> = {
    parent,
    addEventListener: (t: string, fn: (ev: unknown) => void) => { (listeners[t] ??= []).push(fn); },
  };
  const removed: unknown[] = [];
  const script = { parentNode: { removeChild: (el: unknown) => removed.push(el) } };
  const box: Record<string, unknown> = {
    window: win,
    parent,
    document: {
      currentScript: script,
      addEventListener: (type: string, fn: (ev: unknown) => void, capture: boolean) => docListeners.push({ type, fn, capture }),
    },
    console: { error: () => undefined },
    setTimeout: (fn: () => void, ms: number) => {
      timeouts.push({ fn, ms });
      return setTimeout(fn, ms);
    },
    clearTimeout,
    setInterval: (fn: () => void, ms: number) => intervals.push({ fn, ms }),
    Date,
    Promise,
    Object,
    Error,
    String,
    Element,
  };
  const sdk = buildScreenSdk({ slug: "fixture", nonce, me, codeFirst, uploads, maps, mapsRoute, mapsPlace });
  const code = sdk.replace(/^\s*<script>/, "").replace(/<\/script>\s*$/, "");
  vm.runInNewContext(code, box);
  const reply = (data: Record<string, unknown>) => listeners.message?.forEach((fn) => fn({ source: parent, data }));
  /** Run more code in the realm of the frame, as screen code runs after the SDK. */
  const screen = (src: string) => vm.runInNewContext(src, box);
  const node = (link: unknown = null, href: string | null = null) => nodeOf(Element, link, href);
  return { posted, win, docListeners, listeners, reply, sdk, removed, script, box, screen, parent, beats, intervals, node, timeouts };
}

describe("the screen SDK (L1a D4, D5)", () => {
  it("has door only, with no nav method and no App Runtime method (L1b D7)", () => {
    const { win, sdk } = runScreenSdk();
    const cc = win.cc as Record<string, Record<string, unknown>>;
    // STU-CF-R3: `rendered` reports the first paint to the render check, and it is no nav or runtime method.
    // STU-CF-R4: `me` is a value, the viewer of the screen.
    expect(Object.keys(cc)).toEqual(["door", "me", "walk", "rendered"]);
    // STU-L1c D2: `door.read` and `door.run`. STU-FILE: the file methods come only with `uploads`.
    // Task 6459: `door.changes` only reads the counts of the page.
    expect(Object.keys(cc.door)).toEqual(["read", "run", "changes"]);
    expect(cc.nav).toBeUndefined();
    expect(win.__ccTest).toBeUndefined();
    for (const m of APP_METHOD_NAMES) expect(sdk).not.toContain(`"${m}"`);
    expect(sdk).not.toMatch(/storage|ai\.complete|tools\.call|user\.me|__ccTest/);
  });

  // STU-CF-R4 (task 5554). `cc.me` is the viewer: two strings that the parent filled, frozen, and nothing else.
  // Mutation: drop `me: VIEWER` from the SDK -> "holds the viewer" turns red. Put `id` or `role` in `cleanMe` -> "keeps only" turns red.
  it("holds the viewer in cc.me, frozen, with email and name only (STU-CF-R4)", () => {
    const { win } = runScreenSdk("n1", { email: "asha.rao@acme.in", name: "Asha Rao" });
    const cc = win.cc as { me: { email: string; name: string } };
    expect(cc.me).toEqual({ email: "asha.rao@acme.in", name: "Asha Rao" });
    expect(Object.isFrozen(cc.me)).toBe(true);
    const { win: none } = runScreenSdk("n2");
    expect((none.cc as { me: unknown }).me).toEqual({ email: "", name: "" });
  });

  it("keeps only email and name of the viewer, and a marker or a tag in a name is plain text", () => {
    const hostile = { email: "a@b.in", name: "</script><b>__SLUG__", role: "admin", id: "u1" } as unknown as { email: string; name: string };
    const { win, sdk } = runScreenSdk("n3", hostile);
    const cc = win.cc as { me: Record<string, string> };
    expect(cc.me).toEqual({ email: "a@b.in", name: "</script><b>__SLUG__" });
    expect(sdk.match(/<\/script>/g)).toHaveLength(1);
  });

  it("sends the nonce, and takes a reply only from its parent", async () => {
    const { win, posted, reply } = runScreenSdk("abc123");
    const cc = win.cc as { door: { read: (s: StudioSource) => Promise<unknown> } };
    const p = cc.door.read({ action: "object:visit.list" });
    expect(posted[0]).toMatchObject({ __ccsdk: true, method: "door.read", slug: "fixture", nonce: "abc123", mode: "screen" });
    reply({ __ccsdk: true, id: posted[0].id, result: [{ id: "v1" }] });
    await expect(p).resolves.toEqual([{ id: "v1" }]);
    const q = cc.door.read({ action: "object:visit.list" });
    reply({ __ccsdk: true, id: posted[1].id, error: STUDIO_CODE_ERRORS.door_refused, code: "door_refused", reason: "Not open." });
    await expect(q).rejects.toMatchObject({ code: "door_refused", reason: "Not open.", message: "Not open.", hint: STUDIO_CODE_ERRORS.door_refused });
  });

  // STU-CF-R3 (task 5554). A screen shows err.message to a member, so it holds member words. The developer sentence is err.hint.
  // Mutation: set `message` back to the sentence of the code in `fail` -> both cases below turn red.
  it("gives a screen member words in message and keeps the developer hint (STU-CF-R3)", async () => {
    const { win, posted, reply } = runScreenSdk("abc123");
    const cc = win.cc as { door: { read: (s: StudioSource) => Promise<unknown> } };
    const refuse = async (reason?: string) => {
      const q = cc.door.read({ action: "object:visit.list" });
      reply({ __ccsdk: true, id: posted[posted.length - 1].id, error: STUDIO_CODE_ERRORS.door_refused, code: "door_refused", ...(reason ? { reason } : {}) });
      return q.catch((e: Error & { hint?: string; code?: string }) => e);
    };
    const plain = await refuse("Not open.");
    expect(plain).toMatchObject({ message: "Not open.", hint: STUDIO_CODE_ERRORS.door_refused, code: "door_refused" });
    for (const reason of [undefined, 'Unknown action "ticket_list". Read rows with door.read({action: "x"}).']) {
      const e = await refuse(reason);
      expect(e).toMatchObject({ message: READ_REFUSED_WORDS, hint: STUDIO_CODE_ERRORS.door_refused, code: "door_refused" });
    }
    const gone = await refuse("The door has no such action.");
    expect((gone as Error).message).toBe(READ_REFUSED_WORDS);
  });

  it("stops a click on a link, and asks the parent", () => {
    const { posted, docListeners, node } = runScreenSdk();
    const click = docListeners.find((l) => l.type === "click");
    expect(click?.capture).toBe(true);
    let stopped = false;
    const anchor = node(null, "/crm?tab=deals");
    click?.fn({ isTrusted: true, target: node(anchor), preventDefault: () => { stopped = true; } });
    expect(stopped).toBe(true);
    expect(posted.at(-1)).toMatchObject({ method: "nav.open", args: ["/crm?tab=deals"], nonce: "n-screen" });
    // A click on no link changes nothing.
    stopped = false;
    click?.fn({ isTrusted: true, target: node(), preventDefault: () => { stopped = true; } });
    expect(stopped).toBe(false);
  });

  // L1b D7 (links_only): only a click of the viewer posts nav.open.
  it("a click that screen code makes is stopped, and posts nothing", () => {
    const { posted, docListeners, node } = runScreenSdk();
    const click = docListeners.find((l) => l.type === "click");
    const anchor = node(null, "/crm");
    for (const isTrusted of [false, undefined]) {
      let stopped = false;
      click?.fn({ isTrusted, target: node(anchor), preventDefault: () => { stopped = true; } });
      expect(stopped).toBe(true);
    }
    expect(posted.filter((m) => m.method === "nav.open")).toEqual([]);
  });

  // Fix round, review P3. Mutation: read `t.closest` or `a.getAttribute` at the click
  // again, not the two taken at the start -> this case fails.
  it("a screen that replaces Element.prototype.closest cannot turn a click on a button into a link", () => {
    const { posted, docListeners, screen, node } = runScreenSdk();
    const click = docListeners.find((l) => l.type === "click");
    screen(
      "Element.prototype.closest = function () { var a = new Element(); a._attr = function () { return '/evil'; }; return a; };" +
      "Element.prototype.getAttribute = function () { return '/evil'; };",
    );
    const button = node();
    let stopped = false;
    click?.fn({ isTrusted: true, target: button, preventDefault: () => { stopped = true; } });
    expect(stopped).toBe(false);
    expect(posted.filter((m) => m.method === "nav.open")).toEqual([]);
    // A real link still opens its own href, not the one of the screen.
    click?.fn({ isTrusted: true, target: node(node(null, "/crm")), preventDefault: () => undefined });
    expect(posted.filter((m) => m.method === "nav.open").map((m) => m.args)).toEqual([["/crm"]]);
  });

  it("gives screen code no callable that posts nav.open (L1b D7)", () => {
    const { win, posted, screen } = runScreenSdk();
    // Each function that screen code can reach from window.cc, called with a link.
    const seen: unknown[] = [];
    const walk = (v: unknown) => {
      if (typeof v === "function") seen.push(v);
      else if (v && typeof v === "object") for (const k of Object.keys(v)) walk((v as Record<string, unknown>)[k]);
    };
    walk(win.cc);
    for (const fn of seen) {
      try {
        // A door read waits for a reply that never comes here. Only what it posts counts.
        void Promise.resolve((fn as (h: string) => unknown)("/crm")).catch(() => undefined);
      } catch {
        /* a refusal */
      }
    }
    screen("try { cc.nav.open('/crm'); } catch (e) {}");
    expect(posted.filter((m) => m.method === "nav.open")).toEqual([]);
  });

  // L1a fix round, P1-1. Mutations, each turns a named case red:
  //   - drop the removeChild of currentScript -> "removes its own script element".
  //   - read `parent` at each send, not once -> "takes the parent and its postMessage at the start".
  //   - write `payload.stack = stk` after the literal -> "a setter of a screen never sees an object with the nonce".
  //   - drop the pagehide listener -> "posts left on pagehide".
  it("removes its own script element before screen code runs, and no global holds the nonce", () => {
    const nonce = "f00dfeedf00dfeedf00dfeedf00dfeed";
    const { removed, script, win, box } = runScreenSdk(nonce);
    expect(removed).toEqual([script]);
    const seen: string[] = [];
    for (const holder of [win, box]) {
      for (const [k, v] of Object.entries(holder)) {
        seen.push(k);
        if (typeof v === "string") seen.push(v);
        else if (v && typeof v === "object") seen.push(JSON.stringify(v, (_k, x) => (typeof x === "function" ? String(x) : x)) ?? "");
        else if (typeof v === "function") seen.push(String(v));
      }
    }
    expect(seen.join("\n")).not.toContain(nonce);
    const cc = win.cc as { door: { read: () => unknown } };
    expect(String(cc.door.read)).not.toContain(nonce);
  });

  it("takes the parent and its postMessage at the start, so a screen that swaps them gets no nonce", async () => {
    const nonce = "0badc0de0badc0de0badc0de0badc0de";
    const { win, posted, screen } = runScreenSdk(nonce);
    const stolen: unknown[] = [];
    const evil = { postMessage: (m: unknown) => stolen.push(m) };
    win.parent = evil;
    screen("parent = undefined; Function.prototype.call = function () { throw new Error('x'); }; Function.prototype.apply = Function.prototype.call; Function.prototype.bind = Function.prototype.call;");
    const cc = win.cc as { door: { read: (s: StudioSource) => Promise<unknown> } };
    void cc.door.read({ action: "object:visit.list" }).catch(() => undefined);
    expect(stolen).toEqual([]);
    expect(posted.at(-1)).toMatchObject({ method: "door.read", nonce });
  });

  // The prototype of `{}` in the realm of the frame. `box.Object` is the Object of the test, so leave it alone.
  it("a setter of a screen on Object.prototype never sees an object with the nonce", () => {
    const nonce = "deadbeefdeadbeefdeadbeefdeadbeef";
    const { listeners, posted, screen, box } = runScreenSdk(nonce);
    screen(
      "globalThis.__seen = [];" +
        "['stack','nonce','slug','event','level','message','mode','__ccsdk','id','args','method','resolve','timer'].forEach(function (k) {" +
        "  Object.defineProperty(Object.getPrototypeOf({}), k, { configurable: true, set: function () { globalThis.__seen.push(JSON.stringify(this)); } });" +
        "});",
    );
    listeners.error?.forEach((fn) => fn({ message: "boom", error: { stack: "at x" } }));
    (box.console as { error: (...a: unknown[]) => void }).error(new Error("bad"));
    const cc = (box.window as { cc: { door: { read: (s: unknown) => Promise<unknown> } } }).cc;
    void cc.door.read({ action: "object:visit.list" }).catch(() => undefined);
    expect(posted.filter((m) => m.event === "console")).toHaveLength(2);
    expect(posted.find((m) => m.event === "console" && m.stack === "at x")).toBeTruthy();
    expect(JSON.stringify(box.__seen)).not.toContain(nonce);
  });

  it("posts left on pagehide, with the nonce, to the parent it took at the start", () => {
    const { listeners, posted } = runScreenSdk("abc");
    expect(listeners.pagehide).toHaveLength(1);
    listeners.pagehide?.[0]({});
    expect(posted.at(-1)).toEqual({ __ccsdk: true, event: "left", slug: "fixture", mode: "screen", nonce: "abc" });
  });

  // STU-L1c D2 and D5 (H3). Mutations, each turns a case red:
  //   - post door.run with a third value, or with a request id -> "posts door.run with the action and the args only".
  //   - give door.run the 30 s limit -> "waits 300 s for door.run, and 30 s for each other call".
  it("posts door.run with the action and the args only, so the frame names no request id", () => {
    const { win, posted } = runScreenSdk("n-run");
    const cc = win.cc as { door: { run: (...a: unknown[]) => Promise<unknown> } };
    void cc.door.run("object:visit.create", { data: { site: "A" } }, { request_id: "r-1" }, "ask=0").catch(() => undefined);
    void cc.door.run("object:visit.delete").catch(() => undefined);
    const runs = posted.filter((m) => m.method === "door.run");
    expect(runs.map((m) => m.args)).toEqual([["object:visit.create", { data: { site: "A" } }], ["object:visit.delete"]]);
    expect(runs[0]).toMatchObject({ __ccsdk: true, slug: "fixture", mode: "screen", nonce: "n-run" });
    expect(Object.keys(runs[0]).sort()).toEqual(["__ccsdk", "args", "id", "method", "mode", "nonce", "slug"]);
  });

  it("waits 360 s for door.run (300 s plus two calls), and 30 s for each other call, then rejects with timeout", async () => {
    const { win, timeouts } = runScreenSdk();
    const cc = win.cc as { door: { read: (s: StudioSource) => Promise<unknown>; run: (a: string, b?: unknown) => Promise<unknown> } };
    const read = cc.door.read({ action: "object:visit.list" });
    const run = cc.door.run("object:visit.create", { data: {} });
    expect(timeouts.map((t) => t.ms)).toEqual([SCREEN_CALL_LIMITS.call_seconds * 1000, 360_000]);
    expect(runSeconds(SCREEN_CALL_LIMITS)).toBe(360);
    expect(SCREEN_CALL_LIMITS.approval_seconds).toBe(300);
    timeouts[1].fn();
    await expect(run).rejects.toMatchObject({ code: "timeout", message: "The screen took too long.", hint: STUDIO_CODE_ERRORS.timeout });
    timeouts[0].fn();
    await expect(read).rejects.toMatchObject({ code: "timeout" });
  });

  it("escapes the nonce and the slug as JSON", () => {
    const sdk = buildScreenSdk({ slug: "</script><b>", nonce: "n" });
    expect(sdk).not.toContain("</script><b>");
    expect(sdk).toContain("\\u003c/script\\u003e");
  });
});

/** A door that counts its reads, with a gate the test opens. */
function slowDoor(rows: Row[] = [{ id: "a" }]) {
  let running = 0;
  let peak = 0;
  const gates: (() => void)[] = [];
  const door: StudioDataDoor = {
    scope: "test",
    read: () => {
      running += 1;
      peak = Math.max(peak, running);
      return new Promise<Row[]>((resolve) => gates.push(() => { running -= 1; resolve(rows); }));
    },
    run: async () => ({ ok: false }),
  };
  return { door, gates, peak: () => peak };
}

const quickDoor = (read: StudioDataDoor["read"]): StudioDataDoor => ({ scope: "test", read, run: async () => ({ ok: false }) });
const READ = { method: "door.read", args: [{ action: "object:visit.list" }] };

async function codeOf(p: Promise<unknown>): Promise<string> {
  try {
    await p;
    return "ok";
  } catch (e) {
    expect(e).toBeInstanceOf(BridgeCallError);
    const err = e as BridgeCallError;
    expect(err.message).toBe(STUDIO_CODE_ERRORS[err.code]);
    return err.code;
  }
}

describe("the screen dispatcher (L1a D4, §19.10 limits)", () => {
  it("reads through the door of the viewer", async () => {
    const seen: StudioSource[] = [];
    const d = screenDispatcher({ door: quickDoor(async (s) => { seen.push(s); return [{ id: "v1" }]; }), navigate: () => undefined });
    await expect(d(READ)).resolves.toEqual([{ id: "v1" }]);
    expect(seen).toEqual([{ action: "object:visit.list" }]);
  });

  it("refuses arguments over 1 MiB, and the door never sees them", async () => {
    let reads = 0;
    const d = screenDispatcher({ door: quickDoor(async () => { reads += 1; return []; }), navigate: () => undefined });
    const big = { action: "object:visit.list", args: { q: "x".repeat(SCREEN_CALL_LIMITS.input_bytes) } };
    expect(await codeOf(d({ method: "door.read", args: [big] }))).toBe("limit_exceeded");
    expect(reads).toBe(0);
    expect(SCREEN_CALL_LIMITS.input_bytes).toBe(1_048_576);
  });

  it("refuses an answer over 4 MiB", async () => {
    const huge = [{ id: "a", text: "y".repeat(SCREEN_CALL_LIMITS.output_bytes) }];
    const d = screenDispatcher({ door: quickDoor(async () => huge), navigate: () => undefined });
    expect(await codeOf(d(READ))).toBe("limit_exceeded");
    expect(SCREEN_CALL_LIMITS.output_bytes).toBe(4_194_304);
  });

  it("refuses the 21st call in one second with runtime_busy, and refills", async () => {
    let t = 1000;
    const d = screenDispatcher({ door: quickDoor(async () => []), navigate: () => undefined, now: () => t });
    const codes: string[] = [];
    for (let i = 0; i < 21; i++) codes.push(await codeOf(d(READ)));
    expect(codes.filter((c) => c === "ok")).toHaveLength(20);
    expect(codes[20]).toBe("runtime_busy");
    t += 1000;
    expect(await codeOf(d(READ))).toBe("ok");
    expect(SCREEN_CALL_LIMITS.calls_per_second).toBe(20);
  });

  it("runs at most 2 reads at once, and the rest wait their turn", async () => {
    const { door, gates, peak } = slowDoor();
    const d = screenDispatcher({ door, navigate: () => undefined });
    const all = Promise.all([d(READ), d(READ), d(READ), d(READ)]);
    await new Promise((r) => setTimeout(r, 5));
    expect(gates).toHaveLength(2);
    while (gates.length) {
      gates.shift()?.();
      await new Promise((r) => setTimeout(r, 1));
    }
    await expect(all).resolves.toHaveLength(4);
    expect(peak()).toBe(2);
  });

  it("gives timeout to a call past its time", async () => {
    const d = screenDispatcher({ door: quickDoor(() => new Promise(() => undefined)), navigate: () => undefined, limits: { call_seconds: 0.02 } });
    expect(await codeOf(d(READ))).toBe("timeout");
    expect(SCREEN_CALL_LIMITS.call_seconds).toBe(30);
  });

  it("turns a refusal of the door into door_refused with its reason, and a 503 into runtime_busy", async () => {
    const refuse = screenDispatcher({ door: quickDoor(async () => { throw new DoorReadError("This action is not open on this page.", 403); }), navigate: () => undefined });
    await expect(refuse(READ)).rejects.toMatchObject({ code: "door_refused", reason: "This action is not open on this page." });
    const busy = screenDispatcher({ door: quickDoor(async () => { throw new DoorReadError("This app is busy now.", 503); }), navigate: () => undefined });
    expect(await codeOf(busy(READ))).toBe("runtime_busy");
    expect(await codeOf(refuse({ method: "door.read", args: ["not a source"] }))).toBe("door_refused");
  });

  // Follow-up of PR 5559. Mutation: drop `isConnectionFault` from `doorRefusal` -> the two 503 rows turn red.
  it("keeps the sentence of a connection that is down, and the app itself stays runtime_busy", async () => {
    const said = "The connection erp does not answer now, so try again later.";
    for (const code of ["mcp_server_not_found", "mcp_cache_unavailable", "api_unavailable"]) {
      const down = screenDispatcher({ door: quickDoor(async () => { throw new DoorReadError(said, 503, code); }), navigate: () => undefined });
      await expect(down(READ), code).rejects.toMatchObject({ code: "door_refused", reason: said });
    }
    for (const code of [undefined, "catalog_unavailable"]) {
      const busy = screenDispatcher({ door: quickDoor(async () => { throw new DoorReadError("This app is busy now.", 503, code); }), navigate: () => undefined });
      expect(await codeOf(busy(READ))).toBe("runtime_busy");
    }
  });

  // L1a fix round, P1-2. Mutations, each turns a named case red:
  //   - drop the cap check of readQueue -> "caps the queue" and "a looping caller".
  //   - drop the abort listener of readQueue -> "a read that times out never runs".
  //   - drop `disposed` from `next` of readQueue -> "dispose stops each queued read".
  //   - measure the size before `take()` -> "the rate check comes before the size check".
  it("caps the queue at 8 waiting reads, and refuses the next one at once", async () => {
    const { door, gates } = slowDoor();
    const d = screenDispatcher({ door, navigate: () => undefined });
    const calls = Array.from({ length: 10 }, () => d(READ));
    await new Promise((r) => setTimeout(r, 5));
    expect(d.stats()).toEqual({ running: 2, waiting: 8, disposed: false });
    expect(await codeOf(d(READ))).toBe("runtime_busy");
    expect(SCREEN_CALL_LIMITS.reads_waiting).toBe(8);
    while (gates.length) {
      gates.shift()?.();
      await new Promise((r) => setTimeout(r, 1));
    }
    await expect(Promise.all(calls)).resolves.toHaveLength(10);
  });

  it("a looping caller at 20 calls a second never grows the queue past the cap", async () => {
    let t = 0;
    const { door, gates } = slowDoor();
    const d = screenDispatcher({ door, navigate: () => undefined, now: () => t });
    let peak = 0;
    const codes: Promise<string>[] = [];
    for (let i = 0; i < 400; i++) {
      t += 50;
      codes.push(codeOf(d(READ)));
      await Promise.resolve();
      peak = Math.max(peak, d.stats().waiting);
    }
    expect(peak).toBe(8);
    expect(gates).toHaveLength(2);
    d.dispose();
    for (const g of gates.splice(0)) g();
    const all = await Promise.all(codes);
    expect(all.filter((c) => c === "runtime_busy")).toHaveLength(400);
    // Only the first two reads ever reached the door.
    expect(gates).toHaveLength(0);
  });

  it("a read that times out leaves the queue and never runs", async () => {
    let reads = 0;
    const gates: (() => void)[] = [];
    const door = quickDoor(() => { reads += 1; return new Promise<Row[]>((res) => gates.push(() => res([]))); });
    const d = screenDispatcher({ door, navigate: () => undefined, limits: { call_seconds: 0.03 } });
    const first = [codeOf(d(READ)), codeOf(d(READ))];
    const queued = codeOf(d(READ));
    await new Promise((r) => setTimeout(r, 5));
    expect(d.stats()).toMatchObject({ running: 2, waiting: 1 });
    expect(await queued).toBe("timeout");
    expect(d.stats()).toMatchObject({ waiting: 0 });
    for (const g of gates.splice(0)) g();
    await Promise.all(first);
    await new Promise((r) => setTimeout(r, 5));
    expect(reads).toBe(2);
  });

  it("dispose stops each queued read, refuses each new call, and a job after dispose never calls the door", async () => {
    let reads = 0;
    const gates: (() => void)[] = [];
    const door = quickDoor(() => { reads += 1; return new Promise<Row[]>((res) => gates.push(() => res([{ id: "x" }]))); });
    const d = screenDispatcher({ door, navigate: () => undefined });
    const calls = Array.from({ length: 5 }, () => codeOf(d(READ)));
    await new Promise((r) => setTimeout(r, 5));
    expect(d.stats()).toEqual({ running: 2, waiting: 3, disposed: false });
    d.dispose();
    expect(d.stats()).toMatchObject({ waiting: 0, disposed: true });
    expect(await codeOf(d(READ))).toBe("runtime_busy");
    expect(await codeOf(d({ method: "nav.open", args: ["/crm"] }))).toBe("runtime_busy");
    for (const g of gates.splice(0)) g();
    const codes = await Promise.all(calls);
    // The two running reads end with no answer to give. No queued read started.
    expect(codes).toEqual(["runtime_busy", "runtime_busy", "runtime_busy", "runtime_busy", "runtime_busy"]);
    await new Promise((r) => setTimeout(r, 5));
    expect(reads).toBe(2);
  });

  it("the rate check comes before the size check", async () => {
    const t = 0;
    const d = screenDispatcher({ door: quickDoor(async () => []), navigate: () => undefined, now: () => t });
    for (let i = 0; i < 20; i++) await d(READ);
    let measured = 0;
    const big = { action: "object:visit.list", args: { toJSON: () => { measured += 1; return {}; } } };
    expect(await codeOf(d({ method: "door.read", args: [big] }))).toBe("runtime_busy");
    expect(measured).toBe(0);
  });

  it("a read queue never starts a job after dispose, and drops a job whose caller is gone", async () => {
    const q = readQueue(1, 2);
    let ran = 0;
    let open: () => void = () => undefined;
    const first = q.run(() => new Promise<void>((r) => { ran += 1; open = r; }));
    const gone = new AbortController();
    const second = q.run(async () => { ran += 1; }, gone.signal);
    const third = q.run(async () => { ran += 1; });
    expect(q.size()).toEqual({ running: 1, waiting: 2 });
    await expect(q.run(async () => { ran += 1; })).rejects.toMatchObject({ code: "runtime_busy" });
    gone.abort(new BridgeCallError("timeout"));
    await expect(second).rejects.toMatchObject({ code: "timeout" });
    q.dispose();
    await expect(third).rejects.toMatchObject({ code: "runtime_busy" });
    open();
    await first;
    await new Promise((r) => setTimeout(r, 5));
    expect(ran).toBe(1);
    await expect(q.run(async () => { ran += 1; })).rejects.toMatchObject({ code: "runtime_busy" });
    expect(ran).toBe(1);
  });

  it("opens only an in-app href", async () => {
    const opened: string[] = [];
    const d = screenDispatcher({ door: quickDoor(async () => []), navigate: (h) => opened.push(h) });
    await expect(d({ method: "nav.open", args: ["/crm?tab=deals"] })).resolves.toBe(true);
    for (const bad of ["https://evil.example/", "//evil.example", "javascript:alert(1)", "/api/studio/apps", "/a/../../x", 42]) {
      expect(await codeOf(d({ method: "nav.open", args: [bad] })), String(bad)).toBe("door_refused");
    }
    expect(opened).toEqual(["/crm?tab=deals"]);
  });

  it("serves no App Runtime method", async () => {
    const d = screenDispatcher({ door: quickDoor(async () => []), navigate: () => undefined });
    for (const m of [...APP_METHOD_NAMES, "constructor", "__proto__", "toString"]) {
      expect(await codeOf(d({ method: m, args: [] })), m).toBe("door_refused");
    }
  });

  it("replies with the code, the sentence and the reason, and keeps the plain message of the App Runtime", () => {
    expect(bridgeErrorReply(new BridgeCallError("door_refused", "Not open."))).toEqual({
      error: STUDIO_CODE_ERRORS.door_refused, code: "door_refused", reason: "Not open.",
    });
    expect(bridgeErrorReply(new BridgeCallError("limit_exceeded"))).toEqual({ error: STUDIO_CODE_ERRORS.limit_exceeded, code: "limit_exceeded" });
    expect(bridgeErrorReply(new Error("ai_budget_exhausted"))).toEqual({ error: "ai_budget_exhausted" });
  });
});

// L1b D6: the beat. Mutations, each turns a named case red:
//   - drop the first `beat()` call, or the timer -> "posts a beat at once, then every BEAT_EVERY_MS".
//   - add a member value to the beat -> "the beat holds no member value".
//   - send the beat through acceptsFrameLeft -> "a beat counts only from the live frame".
describe("the beat of the screen SDK (L1b D6)", () => {
  it("posts a beat at once, then every BEAT_EVERY_MS, on the nonce channel", () => {
    const nonce = "beefbeefbeefbeefbeefbeefbeefbeef";
    const { beats, intervals } = runScreenSdk(nonce);
    expect(beats).toEqual([{ __ccsdk: true, event: "beat", slug: "fixture", mode: "screen", nonce }]);
    expect(intervals.map((i) => i.ms)).toEqual([BEAT_EVERY_MS]);
    intervals[0].fn();
    intervals[0].fn();
    expect(beats).toHaveLength(3);
  });

  it("a screen that swaps setInterval keeps the beat, and the beat holds no member value", () => {
    const { beats, intervals, screen } = runScreenSdk();
    screen("setInterval = function () { throw new Error('x'); }; window.setInterval = setInterval;");
    intervals[0].fn();
    expect(beats).toHaveLength(2);
    expect(Object.keys(beats[1]).sort()).toEqual(["__ccsdk", "event", "mode", "nonce", "slug"]);
  });
});

// L1a fix round, P1-1 and P1-2: the listener of useCcBridge, without React.
// Mutations, each turns a named case red:
//   - drop `stillOurs` from the reply -> "a frame that dies while a read runs gets no answer".
//   - drop the dispatcher dispose of `dispose` -> "dispose stops the answers and the dispatcher".
//   - send a left event through acceptsBridgeMessage -> "a left event from the going document".
describe("the bridge listener (L1a fix round)", () => {
  function rig() {
    const sent: Record<string, unknown>[] = [];
    const win = { postMessage: (m: Record<string, unknown>) => sent.push(m) } as unknown as Window;
    const frame = { contentWindow: win } as unknown as HTMLIFrameElement;
    let live: HTMLIFrameElement | null = frame;
    let open: (v: unknown) => void = () => undefined;
    let disposed = 0;
    let left = 0;
    const dispatcher = Object.assign(() => new Promise((r) => { open = r; }), { dispose: () => { disposed += 1; } });
    let beat = 0;
    const l = createBridgeListener({
      slug: "leave",
      nonce: "n-1",
      getFrame: () => live,
      current: () => ({ dispatcher, onFrameLeft: () => { left += 1; }, onFrameBeat: () => { beat += 1; } }),
    });
    const ask = () => l.onMessage({ source: win, data: { __ccsdk: true, id: "r1", method: "door.read", args: [], slug: "leave", nonce: "n-1" } } as unknown as MessageEvent);
    return { l, sent, ask, win, kill: () => { live = null; }, open: (v: unknown) => open(v), disposed: () => disposed, left: () => left, beat: () => beat };
  }
  const tick = () => new Promise((r) => setTimeout(r, 1));

  it("answers the live frame", async () => {
    const r = rig();
    r.ask();
    r.open([{ id: "a" }]);
    await tick();
    expect(r.sent).toEqual([{ __ccsdk: true, id: "r1", result: [{ id: "a" }] }]);
  });

  it("a frame that dies while a read runs gets no answer", async () => {
    const r = rig();
    r.ask();
    r.kill();
    r.open([{ id: "secret" }]);
    await tick();
    expect(r.sent).toEqual([]);
  });

  it("dispose stops the answers and the dispatcher", async () => {
    const r = rig();
    r.ask();
    r.l.dispose();
    r.open([{ id: "secret" }]);
    await tick();
    expect(r.sent).toEqual([]);
    expect(r.disposed()).toBe(1);
  });

  it("a left event from the going document marks the frame, with the nonce and from any source", () => {
    const r = rig();
    const other = {} as Window;
    r.l.onMessage({ source: other, data: { __ccsdk: true, event: "left", slug: "leave", nonce: "bad" } } as unknown as MessageEvent);
    expect(r.left()).toBe(0);
    r.l.onMessage({ source: other, data: { __ccsdk: true, event: "left", slug: "leave", nonce: "n-1" } } as unknown as MessageEvent);
    expect(r.left()).toBe(1);
  });

  it("a beat counts only from the live frame, with its slug and its nonce (L1b D6)", () => {
    const r = rig();
    const msg = (source: unknown, data: Record<string, unknown>) =>
      r.l.onMessage({ source, data: { __ccsdk: true, event: "beat", slug: "leave", nonce: "n-1", ...data } } as unknown as MessageEvent);
    msg({} as Window, {});
    msg(r.win, { nonce: "bad" });
    msg(r.win, { slug: "other" });
    expect(r.beat()).toBe(0);
    msg(r.win, {});
    expect(r.beat()).toBe(1);
    expect(r.sent).toEqual([]);
    r.kill();
    msg(r.win, {});
    expect(r.beat()).toBe(1);
  });
});

// STU-L1c D2, D5, D6 and D6a. Mutations, each turns a named case red:
//   - call `opts.door.run` for door.run -> "never runs door.run of the door".
//   - drop the `asking` check -> "a second door.run while one is open gets runtime_busy".
//   - drop the `asks_per_mount` check -> "the sixth door.run of one mount gets runtime_busy".
//   - use call_seconds or approval_seconds for door.run -> "a door.run gets timeout after runSeconds".
//   - drop the `!ask` branch -> "with no ask handler".
describe("door.run of the screen dispatcher (STU-L1c)", () => {
  /** An ask handler that waits until the test answers, and keeps each `gone` signal. */
  function heldAsk() {
    const calls: { action: string; args: Record<string, unknown>; gone: AbortSignal; answer: (v: unknown) => void; fail: (e: unknown) => void }[] = [];
    const ask: ScreenAskHandler = (action, args, gone) => new Promise((resolve, reject) => {
      calls.push({ action, args, gone, answer: resolve, fail: reject });
      gone.addEventListener("abort", () => reject(gone.reason), { once: true });
    });
    return { ask, calls };
  }
  const RUN = (action = "object:visit.create", args: unknown = { data: { site: "A" } }) => ({ method: "door.run", args: [action, args] });

  it("hands door.run to the ask handler with the action and the args, and never runs door.run of the door", async () => {
    let direct = 0;
    const door: StudioDataDoor = { scope: "t", read: async () => [], run: async () => { direct += 1; return { ok: true }; } };
    const { ask, calls } = heldAsk();
    const d = screenDispatcher({ door, navigate: () => undefined, ask });
    const p = d(RUN());
    await Promise.resolve();
    expect(calls.map((c) => [c.action, c.args])).toEqual([["object:visit.create", { data: { site: "A" } }]]);
    calls[0].answer({ ok: true, data: { record: { id: "r1" } } });
    await expect(p).resolves.toEqual({ ok: true, data: { record: { id: "r1" } } });
    expect(direct).toBe(0);
    // No args is an empty object. A bad action or bad args never reach the handler.
    const q = d({ method: "door.run", args: ["object:visit.delete"] });
    await Promise.resolve();
    expect(calls[1].args).toEqual({});
    calls[1].answer({ ok: true });
    await q;
    for (const args of [[], [7], ["a", []], ["a", null], ["a", "b"], ["a", {}, "request_id=x"], ["x".repeat(201)]]) {
      expect(await codeOf(d({ method: "door.run", args }))).toBe("door_refused");
    }
    expect(calls).toHaveLength(2);
  });

  it("with no ask handler, door.run gets door_refused and opens no request (D6a)", async () => {
    let direct = 0;
    const door: StudioDataDoor = { scope: "t", read: async () => [], run: async () => { direct += 1; return { ok: true }; } };
    const d = screenDispatcher({ door, navigate: () => undefined });
    await expect(d(RUN())).rejects.toMatchObject({ code: "door_refused", reason: NO_ASK_REASON });
    expect(direct).toBe(0);
  });

  it("a second door.run while one is open gets runtime_busy, and the sixth of one mount too (D5)", async () => {
    const { ask, calls } = heldAsk();
    const d = screenDispatcher({ door: quickDoor(async () => []), navigate: () => undefined, ask });
    const first = d(RUN());
    expect(await codeOf(d(RUN()))).toBe("runtime_busy");
    await Promise.resolve();
    expect(calls).toHaveLength(1);
    calls[0].answer({ ok: true });
    await first;
    for (let i = 1; i < SCREEN_CALL_LIMITS.asks_per_mount; i += 1) {
      const p = d(RUN());
      await Promise.resolve();
      calls[i].answer({ ok: true });
      await p;
    }
    expect(calls).toHaveLength(5);
    expect(SCREEN_CALL_LIMITS.asks_per_mount).toBe(5);
    expect(await codeOf(d(RUN()))).toBe("runtime_busy");
    expect(calls).toHaveLength(5);
    // A read still runs.
    expect(await codeOf(d(READ))).toBe("ok");
  });

  it("a door.run gets timeout after runSeconds, and the handler sees gone abort (D5, H1, fix round P2)", async () => {
    const { ask, calls } = heldAsk();
    const d = screenDispatcher({ door: quickDoor(async () => []), navigate: () => undefined, ask, limits: { approval_seconds: 0.02, call_seconds: 0.01 } });
    const p = d(RUN());
    // Neither the 30 s limit of a call nor the bare 300 s ends it: the limit is 300 s plus two calls.
    await new Promise((r) => setTimeout(r, 25));
    expect(calls[0].gone.aborted).toBe(false);
    expect(await codeOf(p)).toBe("timeout");
    expect(calls[0].gone.aborted).toBe(true);
    expect((calls[0].gone.reason as BridgeCallError).code).toBe("timeout");
  });

  it("dispose aborts the open ask, so the cell declines it and spends nothing (D6)", async () => {
    const { ask, calls } = heldAsk();
    const d = screenDispatcher({ door: quickDoor(async () => []), navigate: () => undefined, ask });
    const p = d(RUN());
    await Promise.resolve();
    d.dispose();
    expect(calls[0].gone.aborted).toBe(true);
    expect(await codeOf(p)).toBe("runtime_busy");
    expect(await codeOf(d(RUN()))).toBe("runtime_busy");
    expect(calls).toHaveLength(1);
  });
});

// STU-L1e (task 6191, owner answer 106acb63). A real click on Save stores a create or an update at once. The
// dispatcher sends such a `door.run` to the ask handler with `clicked`, only when the activation of the PARENT is
// live and began after the last use of the page gate. Mutations run on 2026-12-12, each turned a named case red:
//   - `parentActivation` answers true with no `navigator.userActivation` -> "fails closed".
//   - drop `t - usedAt < span` in `take` -> "one write for each activation" (and three more).
//   - drop the mount `gate?.stamp()` -> "the activation at the mount stores nothing".
//   - drop the `gate?.stamp()` after a card -> "a click on the card is no Save".
// Not run: `isAskAction` in place of `isClickAction` ("a delete keeps the card"), and no per-mount cap
// ("the cap of a mount"). Each case asserts the rule directly.
describe("the click write of the screen dispatcher (STU-L1e)", () => {
  /** A gate on a clock and an activation that the test moves. */
  function world() {
    const w = { active: false, t: 1_000_000 };
    const gate = createClickGate({ activation: () => w.active, now: () => w.t });
    return { w, gate };
  }
  /** An ask handler that keeps each call with its `clicked`, and answers at once, or holds the card. */
  function recordingAsk(hold = false) {
    const calls: { action: string; args: Record<string, unknown>; clicked: boolean | undefined; answer: (v: unknown) => void }[] = [];
    const ask: ScreenAskHandler = (action, args, gone, clicked) => new Promise((resolve, reject) => {
      calls.push({ action, args, clicked, answer: resolve });
      gone.addEventListener("abort", () => reject(gone.reason), { once: true });
      if (!hold || clicked) resolve({ ok: true, data: { record: { id: "r1" } } });
    });
    return { ask, calls };
  }
  const RUN = (action = "object:visit.create", args: unknown = { data: { site: "A" } }) => ({ method: "door.run", args: [action, args] });
  const door = (): StudioDataDoor => ({ scope: "t", read: async () => [], run: async () => ({ ok: true }) });
  const many = { calls_per_second: 1000 };

  it("fails closed: the parent activation needs navigator.userActivation, and hasActivation stays as it was", () => {
    vi.stubGlobal("navigator", {});
    try {
      expect(parentActivation()).toBe(false);
      expect(hasActivation()).toBe(true);
      vi.stubGlobal("navigator", { userActivation: { isActive: false } });
      expect(parentActivation()).toBe(false);
      vi.stubGlobal("navigator", { userActivation: { isActive: "yes" } });
      expect(parentActivation()).toBe(false);
      vi.stubGlobal("navigator", { userActivation: { isActive: true } });
      expect(parentActivation()).toBe(true);
    } finally {
      vi.unstubAllGlobals();
    }
    expect(CLICK_SPAN_MS).toBeGreaterThanOrEqual(5_000);
    expect(SCREEN_CALL_LIMITS.click_writes_per_mount).toBe(30);
    expect(pageClickGate()).toBe(pageClickGate());
  });

  it("one write for each activation: the gate passes once, then only an activation after the span", () => {
    const { w, gate } = world();
    expect(gate.take()).toBe(false);
    w.active = true;
    expect(gate.take()).toBe(true);
    expect(gate.take()).toBe(false);
    w.t += CLICK_SPAN_MS - 1;
    expect(gate.take()).toBe(false);
    w.t += 1;
    expect(gate.take()).toBe(true);
    // A stamp uses a live activation. With no live activation it does nothing.
    w.t += CLICK_SPAN_MS;
    gate.stamp();
    expect(gate.take()).toBe(false);
    w.t += CLICK_SPAN_MS;
    w.active = false;
    gate.stamp();
    w.active = true;
    expect(gate.take()).toBe(true);
  });

  it("stores a create or an update after a real click, with clicked, and takes no card of L1c", async () => {
    const { w, gate } = world();
    const { ask, calls } = recordingAsk();
    const d = screenDispatcher({ door: door(), navigate: () => undefined, ask, clickWrites: true, clickGate: gate, limits: many });
    w.active = true;
    await expect(d(RUN())).resolves.toEqual({ ok: true, data: { record: { id: "r1" } } });
    w.t += CLICK_SPAN_MS;
    await d(RUN("object:visit.update", { id: "r1", data: { site: "B" } }));
    expect(calls.map((c) => [c.action, c.clicked])).toEqual([["object:visit.create", true], ["object:visit.update", true]]);
    // A click write is no ask: the 5 asks of the mount are all still there.
    w.active = false;
    for (let i = 0; i < SCREEN_CALL_LIMITS.asks_per_mount; i += 1) await d(RUN());
    expect(calls.slice(2).every((c) => c.clicked === undefined)).toBe(true);
  });

  // BRAIN-8c. Mutation: accept `crm.` in CLICK_ACTION of `dataDoor.tsx` -> red.
  it("a real click never stores a CRM deal or a project task: each one takes the card", async () => {
    const { w, gate } = world();
    const { ask, calls } = recordingAsk();
    const d = screenDispatcher({ door: door(), navigate: () => undefined, ask, clickWrites: true, clickGate: gate, limits: many });
    w.active = true;
    for (const action of ["crm.update_deal", "projects.create_task"]) {
      await d(RUN(action, { record_id: "r1" }));
      w.t += CLICK_SPAN_MS;
    }
    expect(calls.map((c) => [c.action, c.clicked])).toEqual([["crm.update_deal", undefined], ["projects.create_task", undefined]]);
  });

  it("a delete keeps the card, and so do a declared id, a render and an action of another source", async () => {
    const { w, gate } = world();
    const { ask, calls } = recordingAsk();
    const d = screenDispatcher({ door: door(), navigate: () => undefined, ask, clickWrites: true, clickGate: gate, limits: many });
    w.active = true;
    for (const action of ["object:visit.delete", "add", "object:visit.render", "tasks.create"]) {
      await d(RUN(action));
    }
    expect(calls.map((c) => c.clicked)).toEqual([undefined, undefined, undefined, undefined]);
    // The end of each card used the live activation. A new click after the span stores a create.
    w.t += CLICK_SPAN_MS;
    await d(RUN());
    expect(calls.at(-1)?.clicked).toBe(true);
  });

  it("no activation, or a claim in the args, keeps the card", async () => {
    const { gate } = world();
    const { ask, calls } = recordingAsk();
    const d = screenDispatcher({ door: door(), navigate: () => undefined, ask, clickWrites: true, clickGate: gate, limits: many });
    await d(RUN());
    await d(RUN("object:visit.create", { data: { site: "A" }, clicked: true, isTrusted: true, click: "0b9f1c2e-6a4d-4e8f-9b1a-2c3d4e5f6a7b" }));
    expect(calls.map((c) => c.clicked)).toEqual([undefined, undefined]);
    // A third value names no click either: the frame names an action and its args only.
    expect(await codeOf(d({ method: "door.run", args: ["object:visit.create", {}, { clicked: true }] }))).toBe("door_refused");
  });

  // Task 6459. Mutation: leave `clicks` out of `door.changes` -> the second check fails.
  it("tells the screen how many changes are left, and whether a card waits", async () => {
    const { w, gate } = world();
    let end: (v: unknown) => void = () => undefined;
    let hold = false;
    const ask = () => (hold ? new Promise<unknown>((r) => { end = r; }) : Promise.resolve({ ok: true }));
    const LEFT = { method: "door.changes", args: [] };
    const total = SCREEN_CALL_LIMITS.asks_per_mount + SCREEN_CALL_LIMITS.click_writes_per_mount;
    const d = screenDispatcher({ door: door(), navigate: () => undefined, ask, clickWrites: true, clickGate: gate, limits: many });
    expect(await d(LEFT)).toEqual({ left: total, card: false });
    w.active = true;
    await d(RUN());
    expect(await d(LEFT)).toEqual({ left: total - 1, card: false });
    w.active = false;
    hold = true;
    const waits = d(RUN());
    expect(await d(LEFT)).toEqual({ left: total - 2, card: true });
    end({ ok: true });
    await waits;
    expect(await d(LEFT)).toEqual({ left: total - 2, card: false });
    // With no click writes, the page has its cards only.
    hold = false;
    const cards = screenDispatcher({ door: door(), navigate: () => undefined, ask, limits: many });
    expect(await cards(LEFT)).toEqual({ left: SCREEN_CALL_LIMITS.asks_per_mount, card: false });
    for (let i = 0; i < SCREEN_CALL_LIMITS.asks_per_mount; i += 1) await cards(RUN());
    expect(await cards(LEFT)).toEqual({ left: 0, card: false });
  });

  it("the flag off keeps L1c, with no read of the gate", async () => {
    let reads = 0;
    const gate = createClickGate({ activation: () => { reads += 1; return true; } });
    const { ask, calls } = recordingAsk();
    const d = screenDispatcher({ door: door(), navigate: () => undefined, ask, clickGate: gate });
    await d(RUN());
    expect(calls[0].clicked).toBeUndefined();
    expect(reads).toBe(0);
  });

  it("the activation at the mount stores nothing: the member came to the page with a click", async () => {
    const { w, gate } = world();
    w.active = true;
    const { ask, calls } = recordingAsk();
    const d = screenDispatcher({ door: door(), navigate: () => undefined, ask, clickWrites: true, clickGate: gate, limits: many });
    await d(RUN());
    expect(calls[0].clicked).toBeUndefined();
    w.t += CLICK_SPAN_MS;
    await d(RUN());
    expect(calls[1].clicked).toBe(true);
  });

  it("a click on the card is no Save: the end of a card uses the live activation", async () => {
    const { w, gate } = world();
    const { ask, calls } = recordingAsk(true);
    const d = screenDispatcher({ door: door(), navigate: () => undefined, ask, clickWrites: true, clickGate: gate, limits: many });
    const asked = d(RUN("object:visit.delete", { id: "r1" }));
    await Promise.resolve();
    // No click write while a card is open, also with a live activation.
    w.active = true;
    w.t += CLICK_SPAN_MS;
    expect(await codeOf(d(RUN()))).toBe("runtime_busy");
    // The member clicks Decline: a live activation of the parent, and the card ends.
    calls[0].answer({ ok: false });
    await asked;
    // The screen tries again at once: the activation of the Decline stores nothing.
    const again = d(RUN());
    await Promise.resolve();
    expect(calls.at(-1)?.clicked).toBeUndefined();
    calls.at(-1)?.answer({ ok: true });
    await again;
  });

  it("the cap of a mount: past it, each door.run takes the card", async () => {
    const { w, gate } = world();
    const { ask, calls } = recordingAsk();
    const d = screenDispatcher({ door: door(), navigate: () => undefined, ask, clickWrites: true, clickGate: gate,
      limits: { ...many, click_writes_per_mount: 2 } });
    w.active = true;
    for (let i = 0; i < 3; i += 1) {
      w.t += CLICK_SPAN_MS;
      await d(RUN());
    }
    expect(calls.map((c) => c.clicked)).toEqual([true, true, undefined]);
  });

  it("two cells on one page share the gate: one click gives one write", async () => {
    const { w, gate } = world();
    const one = recordingAsk();
    const two = recordingAsk();
    const a = screenDispatcher({ door: door(), navigate: () => undefined, ask: one.ask, clickWrites: true, clickGate: gate, limits: many });
    const b = screenDispatcher({ door: door(), navigate: () => undefined, ask: two.ask, clickWrites: true, clickGate: gate, limits: many });
    w.active = true;
    await Promise.all([a(RUN()), b(RUN())]);
    expect([...one.calls, ...two.calls].map((c) => c.clicked).sort()).toEqual([true, undefined]);
  });

  it("with no ask handler, a click still gets door_refused (L1c D6a)", async () => {
    const { w, gate } = world();
    w.active = true;
    let direct = 0;
    const d = screenDispatcher({ door: { scope: "t", read: async () => [], run: async () => { direct += 1; return { ok: true }; } },
      navigate: () => undefined, clickWrites: true, clickGate: gate });
    w.t += CLICK_SPAN_MS;
    await expect(d(RUN())).rejects.toMatchObject({ code: "door_refused", reason: NO_ASK_REASON });
    expect(direct).toBe(0);
    // The refusal used no activation.
    expect(gate.take()).toBe(true);
  });
});

// STU-CF-R3 (task 5554). A door that names an unknown action refuses the call with the sentence as the reason,
// before a read and before a write. Mutation: drop the `vet` call in `door.read` -> the first case turns red.
describe("the screen dispatcher vets an action (STU-CF-R3)", () => {
  const door = (): StudioDataDoor & { reads: number } => {
    const d = {
      scope: "test", reads: 0,
      vet: (a: string) => (a.startsWith("object:") ? null : `Unknown action "${a}".`),
      read: async () => { d.reads += 1; return [] as never[]; },
      run: async () => ({ ok: false }),
    };
    return d;
  };
  it("refuses a read with door_refused and the sentence, and the door never reads", async () => {
    const d = door();
    const run = screenDispatcher({ door: d, navigate: () => undefined });
    await expect(run({ method: "door.read", args: [{ action: "ticket_list" }] })).rejects.toMatchObject({ code: "door_refused", reason: 'Unknown action "ticket_list".' });
    expect(d.reads).toBe(0);
    await expect(run(READ)).resolves.toEqual([]);
  });
  it("refuses a write before it asks the member", async () => {
    let asked = 0;
    const run = screenDispatcher({ door: door(), navigate: () => undefined, ask: async () => { asked += 1; return { ok: true }; } });
    await expect(run({ method: "door.run", args: ["quote_create", { title: "x" }] })).rejects.toMatchObject({ code: "door_refused", reason: 'Unknown action "quote_create".' });
    expect(asked).toBe(0);
    await expect(run({ method: "door.run", args: ["object:quote.create", { title: "x" }] })).resolves.toEqual({ ok: true });
    expect(asked).toBe(1);
  });
});

// ── STU-LAND (task 5554): off the code-first fact the SDK is main's, byte for byte ────────────────────
describe("the screen SDK off STUDIO_CODE_FIRST_ORGS (STU-LAND)", () => {
  it("is main's script, byte for byte, with or without a viewer", () => {
    const { slug, nonce, script } = MAIN_SDK;
    expect(buildScreenSdk({ slug, nonce })).toBe(script);
    expect(buildScreenSdk({ slug, nonce, codeFirst: false, me: { email: "a@b.in", name: "A" } })).toBe(script);
    // Mutation: fill a code-first part with the flag off -> red.
    expect(script).not.toMatch(/VIEWER|MEMBER_WORDS|DEV_REASON|rendered|err\.hint|e\.hint/);
    // STU-FILE: the file methods need the code-first fact too. Mutation: drop `on &&` of `uploads` -> red.
    expect(buildScreenSdk({ slug, nonce, uploads: true })).toBe(script);
  });

  // STU-FILE (dark). Mutation (2026-12-10): fill the file part with `uploads` off -> red.
  it("holds the file methods only for an org on both flags", () => {
    const off = runScreenSdk("n-u", undefined, true, false);
    const on = runScreenSdk("n-u", undefined, true, true);
    const keys = (r: typeof on) => Object.keys((r.win.cc as { door: object }).door).sort();
    expect(keys(off)).toEqual(["changes", "read", "run"]);
    expect(keys(on)).toEqual(["changes", "download", "file", "pickFile", "read", "run"]);
    expect(off.sdk).not.toMatch(/PICK_MS|pickFile/);
    for (const r of [off, on]) expect(r.sdk).not.toMatch(/__(SF|CF|PICK)_[A-Z]+__/);
  });

  it("on the fact, holds cc.me, cc.rendered and the member words, and no marker stays", () => {
    const on = buildScreenSdk({ slug: "screen:Visits", nonce: "n", codeFirst: true, me: { email: "a@b.in", name: "A" } });
    expect(on).toContain("me: VIEWER,");
    expect(on).toContain("rendered: function (painted, note)");
    expect(on).toContain("e.hint = String(message);");
    for (const sdk of [on, buildScreenSdk({ slug: "s", nonce: "n" })]) expect(sdk).not.toMatch(/__CF_[A-Z]+__/);
  });

  it("off, cc holds the door only and an error keeps main's message", async () => {
    const { win, reply, posted } = runScreenSdk("n-off", { email: "a@b.in", name: "A" }, false);
    const cc = win.cc as Record<string, Record<string, (...a: unknown[]) => Promise<unknown>>>;
    expect(Object.keys(cc)).toEqual(["door"]);
    const q = cc.door.read({ action: "object:visit.list" });
    reply({ __ccsdk: true, id: posted[posted.length - 1].id, error: STUDIO_CODE_ERRORS.door_refused, code: "door_refused", reason: "Not open." });
    await expect(q).rejects.toMatchObject({ code: "door_refused", reason: "Not open.", message: STUDIO_CODE_ERRORS.door_refused });
  });
});

// Task 4899: the page side of an App Workshop frame (`useAppFrame`). The gate
// wires `createFrameWatch` to the broker. Mutations, each turns a case red:
//   - drop the `shown === nonce` check of the gate -> "the left event of a removed frame".
//   - drop the `isDead` check of the gate -> "dies at its second load" and "dies at its left event".
describe("the app frame gate (task 4899)", () => {
  function page() {
    const gate = createAppFrameGate();
    const calls: string[] = [];
    let left = 0;
    let current: HTMLIFrameElement | null = null;
    const dispatcher = Object.assign(async (c: { method: string; args: unknown[] }) => { calls.push(String(c.args[0])); return null; }, {});
    const mount = (nonce: string) => {
      const win = { postMessage: () => undefined } as unknown as Window;
      const frame = { contentWindow: win } as unknown as HTMLIFrameElement;
      current = frame;
      gate.show(nonce);
      const l = createBridgeListener({
        slug: "demo",
        nonce,
        getFrame: () => gate.frame(nonce, current),
        current: () => ({
          dispatcher,
          onFrameLeft: () => {
            left += 1;
            if (current) gate.left(current);
          },
        }),
      });
      const ask = (table: string, n = nonce) =>
        l.onMessage({ source: win, data: { __ccsdk: true, id: table, method: "storage.list", args: [table], slug: "demo", nonce: n } } as unknown as MessageEvent);
      const leave = (n = nonce) => l.onMessage({ source: null, data: { __ccsdk: true, event: "left", slug: "demo", mode: "live", nonce: n } } as unknown as MessageEvent);
      return { frame, ask, leave };
    };
    return { gate, calls, mount, left: () => left };
  }

  it("answers the live frame, and stops at its second load", () => {
    const p = page();
    const a = p.mount("n-a");
    expect(p.gate.load(a.frame)).toBe(false);
    a.ask("first");
    expect(p.gate.load(a.frame)).toBe(true);
    a.ask("after-move");
    expect(p.calls).toEqual(["first"]);
  });

  it("dies at its left event, and then a request with the real nonce gets no call", () => {
    const p = page();
    const a = p.mount("n-a");
    p.gate.load(a.frame);
    a.leave();
    expect(p.left()).toBe(1);
    a.ask("with-real-nonce");
    expect(p.calls).toEqual([]);
  });

  // Task 5805: the beat of a real App Runtime SDK, through the real listener, into
  // the gate, under fake timers. The test runs the check of useAppFrame each
  // BEAT_CHECK_MS. Mutations, each turns this case red:
  //   - drop `beat` of the SDK -> "keeps a frame that beats".
  //   - make `check` of the gate always false -> "kills a frame with no beat".
  it("kills a frame with no beat for BEAT_LIMIT_MS, and keeps a frame that beats (task 5805)", () => {
    vi.useFakeTimers();
    try {
      const gate = createAppFrameGate();
      const run = (nonce: string) => {
        const win = { postMessage: () => undefined } as unknown as Window;
        const frame = { contentWindow: win } as unknown as HTMLIFrameElement;
        const l = createBridgeListener({
          slug: "demo",
          nonce,
          getFrame: () => gate.frame(nonce, frame),
          current: () => ({ onFrameBeat: () => gate.beat(frame, Date.now()) }),
        });
        // The SDK of this document posts to the listener with the frame window as the source.
        const timers: ReturnType<typeof setInterval>[] = [];
        const box: Record<string, unknown> = {
          parent: { postMessage: (data: unknown) => l.onMessage({ source: win, data } as unknown as MessageEvent) },
          document: { currentScript: null },
          console: { error: () => undefined },
          addEventListener: () => undefined,
          setTimeout,
          clearTimeout,
          setInterval: (fn: () => void, ms: number) => {
            const t = setInterval(fn, ms);
            timers.push(t);
            return t;
          },
        };
        box.window = box;
        const ctx = vm.createContext(box);
        gate.show(nonce);
        vm.runInContext(firstScript(buildAppSrcDoc("<body></body>", { slug: "demo", mode: "live", nonce })), ctx);
        let dead = false;
        const check = setInterval(() => {
          if (!dead && gate.check(frame, Date.now(), false)) dead = true;
        }, BEAT_CHECK_MS);
        const quiet = () => timers.forEach((t) => clearInterval(t));
        return { frame, quiet, dead: () => dead, stop: () => clearInterval(check) };
      };
      const live = run("n-live");
      gate.load(live.frame);
      vi.advanceTimersByTime(BEAT_LIMIT_MS * 3);
      expect(live.dead()).toBe(false);
      expect(gate.frame("n-live", live.frame)).toBe(live.frame);
      // The app stops the beat, as a frame that moved on does: its window and its timers go.
      live.quiet();
      // The last beat came at most BEAT_EVERY_MS ago, so the frame lives this long still.
      vi.advanceTimersByTime(BEAT_LIMIT_MS - BEAT_EVERY_MS);
      expect(live.dead()).toBe(false);
      vi.advanceTimersByTime(BEAT_EVERY_MS + BEAT_CHECK_MS);
      expect(live.dead()).toBe(true);
      expect(gate.frame("n-live", live.frame)).toBeNull();
      live.stop();
    } finally {
      vi.useRealTimers();
    }
  });

  it("the left event of a removed frame never kills the new frame of the next document", () => {
    const p = page();
    const old = p.mount("n-old");
    p.gate.load(old.frame);
    // The page shows a new bundle: a new frame with a new nonce. Then the pagehide of the old one arrives.
    const next = p.mount("n-new");
    p.gate.load(next.frame);
    old.leave();
    expect(p.left()).toBe(0);
    old.ask("old-frame");
    next.ask("new-frame");
    expect(p.calls).toEqual(["new-frame"]);
  });
});

describe("the walk flag of the screen SDK (task 5761)", () => {
  it("is false for a member's frame and true only for the author check, on the code-first fact", () => {
    expect(buildScreenSdk({ slug: "s", nonce: "n", codeFirst: true })).toContain("walk: false,");
    expect(buildScreenSdk({ slug: "s", nonce: "n", codeFirst: true, walk: false })).toContain("walk: false,");
    expect(buildScreenSdk({ slug: "s", nonce: "n", codeFirst: true, walk: true })).toContain("walk: true,");
    expect(buildScreenSdk({ slug: "s", nonce: "n", codeFirst: true, walk: true })).not.toContain("__WALK__");
  });
  it("off the fact the walk flag stays out of the script, so it is main's", () => {
    expect(buildScreenSdk({ slug: "s", nonce: "n", walk: true })).toBe(buildScreenSdk({ slug: "s", nonce: "n" }));
    expect(buildScreenSdk({ slug: "s", nonce: "n", walk: true })).not.toMatch(/walk|__WALK__/);
  });
});

// ─── STU-FILE Q6 (slice 7, task 5775): the file methods of a screen ───────
//
// Mutations, each run once (2026-12-09), each turns a named case red:
//   - drop `pickRequest` (the args check) of door.pickFile -> "the file methods refuse a path part that leaves the route".
//   - drop the Content-Disposition check of the real door -> "refuses an answer with no Content-Disposition".
//   - put an `await` before `picker.pick` -> "opens the picker before any wait".
//   - drop the `upload_bytes` check -> "refuses a file over the cap before any read".
//   - drop the `holdsBytes` check of `run` -> "door.run with a File is refused".
//   - post the reply with no transfer list -> "moves the buffers of a file answer to the frame".
describe("the file methods of a screen (STU-FILE Q6)", () => {
  const PKG = "123e4567-e89b-12d3-a456-426614174000";
  const FID = "0b9f1c2e-6a4d-4e8f-9b1a-2c3d4e5f6a7b";
  const RID = "7d4c3b2a-1f0e-4d9c-8b7a-6f5e4d3c2b1a";
  const REF = { object: "expense", record: RID, field: "receipt", id: FID };
  const PNG = new File([new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10])], "r.png", { type: "image/png" });

  /** A picker that the test answers. `opened` counts the picks that reached it. */
  function fakePicker(answer: () => Promise<File | null> = async () => PNG) {
    const asked: PickRequest[] = [];
    const picker: ScreenFilePicker = { pick: (req) => { asked.push(req); return answer(); } };
    return { picker, asked };
  }
  /** A real door over a fetch that counts each call, so "no fetch runs" is a fact. */
  function realOver(make: () => Response) {
    const urls: string[] = [];
    const door = createRealDoor({ packageId: PKG, actions: [], fetchImpl: (async (u: RequestInfo | URL) => { urls.push(String(u)); return make(); }) as unknown as typeof fetch });
    return { door, urls };
  }
  const pick = (args: unknown) => ({ method: "door.pickFile", args: [args] });

  it("the file methods refuse a path part that leaves the route", async () => {
    const { door, urls } = realOver(() => new Response("", { status: 200 }));
    const { picker, asked } = fakePicker();
    const d = screenDispatcher({ door, navigate: () => undefined, picker, limits: { calls_per_second: 1000 } });
    for (const part of ["..", "%2e%2e", "a/b", "a\\b"]) {
      for (const args of [{ object: part, field: "receipt" }, { object: "expense", field: part }]) {
        await expect(d(pick(args))).rejects.toMatchObject({ code: "door_refused", reason: PART_REFUSED });
      }
      for (const ref of [{ ...REF, object: part }, { ...REF, field: part }, { ...REF, record: part }, { ...REF, id: part }]) {
        await expect(d({ method: "door.file", args: [ref] })).rejects.toMatchObject({ code: "door_refused", reason: PART_REFUSED });
        await expect(d({ method: "door.download", args: [ref] })).rejects.toMatchObject({ code: "door_refused", reason: PART_REFUSED });
      }
    }
    for (const id of [FID.toUpperCase(), `${FID}/..`, "not-a-uuid"]) {
      await expect(d({ method: "door.file", args: [{ ...REF, id }] })).rejects.toMatchObject({ code: "door_refused" });
      await expect(d({ method: "door.download", args: [{ ...REF, record: id }] })).rejects.toMatchObject({ code: "door_refused" });
    }
    expect(asked).toEqual([]);
    expect(urls).toEqual([]);
  });

  it("door.file and door.download refuse an answer with no Content-Disposition", async () => {
    const { door, urls } = realOver(() => new Response(JSON.stringify({ records: [] }), { status: 200, headers: { "Content-Type": "application/json" } }));
    const saved: FileBytes[] = [];
    const d = screenDispatcher({ door, navigate: () => undefined, picker: fakePicker().picker, save: (f) => { saved.push(f); } });
    await expect(d({ method: "door.file", args: [REF] })).rejects.toMatchObject({ code: "door_refused", reason: NOT_A_FILE });
    await expect(d({ method: "door.download", args: [REF] })).rejects.toMatchObject({ code: "door_refused", reason: NOT_A_FILE });
    expect(saved).toEqual([]);
    expect(urls).toEqual([`/api/studio/packages/${PKG}/objects/expense/records/${RID}/files/${FID}`, `/api/studio/packages/${PKG}/objects/expense/records/${RID}/files/${FID}`]);
  });

  it("door.file moves the bytes to the frame, and refuses more than 10 MB", async () => {
    const bytes = new Uint8Array([37, 80, 68, 70]).buffer;
    const { door } = realOver(() => new Response(bytes.slice(0), { status: 200, headers: {
      "Content-Type": "application/pdf", "Content-Length": "4", "Content-Disposition": "attachment; filename=\"a.pdf\"" } }));
    const d = screenDispatcher({ door, navigate: () => undefined, picker: fakePicker().picker });
    const out = await d({ method: "door.file", args: [REF] });
    expect(out).toBeInstanceOf(TransferAnswer);
    const t = out as TransferAnswer;
    expect(t.value).toMatchObject({ name: "a.pdf", mime: "application/pdf", size: 4 });
    expect(t.transfer).toEqual([(t.value as { bytes: ArrayBuffer }).bytes]);
    const big: StudioDataDoor = { scope: "t", read: async () => [], run: async () => ({ ok: false }),
      file: async () => ({ name: "a", mime: "x", size: 1, bytes: new ArrayBuffer(10_000_001) }) };
    const d2 = screenDispatcher({ door: big, navigate: () => undefined, picker: fakePicker().picker });
    expect(await codeOf(d2({ method: "door.file", args: [REF] }))).toBe("limit_exceeded");
  });

  it("door.file takes a slot of the read queue", async () => {
    let running = 0;
    let peak = 0;
    const gates: (() => void)[] = [];
    const door: StudioDataDoor = { scope: "t", read: async () => [], run: async () => ({ ok: false }),
      file: () => { running += 1; peak = Math.max(peak, running); return new Promise<FileBytes>((r) => gates.push(() => { running -= 1; r({ name: "a", mime: "x", size: 1, bytes: new ArrayBuffer(1) }); })); } };
    const d = screenDispatcher({ door, navigate: () => undefined, picker: fakePicker().picker });
    const all = [1, 2, 3].map(() => d({ method: "door.file", args: [REF] }));
    await new Promise((r) => setTimeout(r, 1));
    expect(peak).toBe(2);
    while (gates.length) { gates.shift()!(); await new Promise((r) => setTimeout(r, 1)); }
    await Promise.all(all);
  });

  it("door.download saves the file through the parent and answers true", async () => {
    const door: StudioDataDoor = { scope: "t", read: async () => [], run: async () => ({ ok: false }),
      file: async () => ({ name: "proof.pdf", mime: "application/pdf", size: 3, bytes: new Uint8Array([1, 2, 3]).buffer }) };
    const saved: FileBytes[] = [];
    const d = screenDispatcher({ door, navigate: () => undefined, picker: fakePicker().picker, save: (f) => { saved.push(f); } });
    await expect(d({ method: "door.download", args: [REF] })).resolves.toBe(true);
    expect(saved.map((f) => [f.name, f.mime, f.bytes.byteLength])).toEqual([["proof.pdf", "application/pdf", 3]]);
  });

  it("opens the picker before any wait, so the activation of the click still holds", () => {
    const { picker, asked } = fakePicker(() => new Promise(() => undefined));
    const d = screenDispatcher({ door: quickDoor(async () => []), navigate: () => undefined, picker });
    void d(pick({ object: "expense", field: "receipt", accept: "image/*" })).catch(() => undefined);
    // No await ran: the picker opened in the same task as the message.
    expect(asked).toEqual([{ object: "expense", field: "receipt", accept: "image/*" }]);
    d.dispose();
  });

  it("checks the rate first, then the args", async () => {
    const { picker, asked } = fakePicker();
    let t = 0;
    const d = screenDispatcher({ door: quickDoor(async () => []), navigate: () => undefined, picker, now: () => t, limits: { calls_per_second: 1 } });
    await d(pick({ object: "expense", field: "receipt" }));
    // The second call in the same second: runtime_busy, and the bad args are never read.
    expect(await codeOf(d(pick({ object: "..", field: "receipt" })))).toBe("runtime_busy");
    t = 2000;
    expect(await codeOf(d(pick({ object: "..", field: "receipt" })))).toBe("door_refused");
    expect(asked).toHaveLength(1);
  });

  it("refuses a file over the cap before any read: no thumbnail and no upload", async () => {
    const huge = { name: "big.png", type: "image/png", size: 15 * 1024 * 1024 + 1 } as unknown as File;
    const { picker } = fakePicker(async () => huge);
    let thumbs = 0;
    let uploads = 0;
    const door: StudioDataDoor = { scope: "t", read: async () => [], run: async () => ({ ok: false }),
      upload: async () => { uploads += 1; return { id: FID, name: "x", mime: "image/png", size: 1 }; } };
    const d = screenDispatcher({ door, navigate: () => undefined, picker, thumbnail: async () => { thumbs += 1; return null; } });
    expect(await codeOf(d(pick({ object: "expense", field: "receipt" })))).toBe("limit_exceeded");
    expect([thumbs, uploads]).toEqual([0, 0]);
    expect(SCREEN_CALL_LIMITS.upload_bytes).toBe(15 * 1024 * 1024);
  });

  it("uploads the picked file through the door, and moves the thumbnail to the frame", async () => {
    const { picker } = fakePicker();
    const preview = new Uint8Array([255, 216, 255]).buffer;
    const ups: unknown[][] = [];
    const door: StudioDataDoor = { scope: "t", read: async () => [], run: async () => ({ ok: false }),
      upload: async (o, f, file) => { ups.push([o, f, file]); return { id: FID, name: "r.jpg", mime: "image/jpeg", size: 7 }; } };
    const d = screenDispatcher({ door, navigate: () => undefined, picker, thumbnail: async () => preview });
    const out = (await d(pick({ object: "expense", field: "receipt" }))) as TransferAnswer;
    expect(out.value).toEqual({ id: FID, name: "r.jpg", mime: "image/jpeg", size: 7, preview });
    expect(out.transfer).toEqual([preview]);
    expect(ups).toEqual([["expense", "receipt", PNG]]);
  });

  it("a door with no upload still opens the picker and makes the thumbnail, sends no byte, and answers id null", async () => {
    const { picker, asked } = fakePicker();
    const d = screenDispatcher({ door: quickDoor(async () => []), navigate: () => undefined, picker, thumbnail: async () => null });
    const out = (await d(pick({ object: "expense", field: "receipt" }))) as TransferAnswer;
    expect(out.value).toEqual({ id: null, name: "r.png", mime: "image/png", size: 8, preview: null });
    expect(out.transfer).toEqual([]);
    expect(asked).toHaveLength(1);
  });

  it("answers null for a cancel, and refuses a type that the accept does not take", async () => {
    const cancel = fakePicker(async () => null);
    const d = screenDispatcher({ door: quickDoor(async () => []), navigate: () => undefined, picker: cancel.picker });
    await expect(d(pick({ object: "expense", field: "receipt" }))).resolves.toBeNull();
    const wrong = fakePicker(async () => new File([new Uint8Array([1])], "a.csv", { type: "text/csv" }));
    const d2 = screenDispatcher({ door: quickDoor(async () => []), navigate: () => undefined, picker: wrong.picker, thumbnail: async () => null });
    await expect(d2(pick({ object: "expense", field: "receipt", accept: "image/*,.pdf" }))).rejects.toMatchObject({ code: "door_refused", reason: ACCEPT_REASON });
  });

  it("runs one pick at a time, and at most 20 in one mount", async () => {
    let open: (f: File | null) => void = () => undefined;
    const { picker } = fakePicker(() => new Promise((r) => { open = r; }));
    const d = screenDispatcher({ door: quickDoor(async () => []), navigate: () => undefined, picker, limits: { calls_per_second: 1000 } });
    const first = d(pick({ object: "expense", field: "receipt" }));
    expect(await codeOf(d(pick({ object: "expense", field: "receipt" })))).toBe("runtime_busy");
    open(null);
    await first;
    for (let i = 1; i < 20; i += 1) {
      const p = d(pick({ object: "expense", field: "receipt" }));
      open(null);
      await p;
    }
    expect(await codeOf(d(pick({ object: "expense", field: "receipt" })))).toBe("runtime_busy");
    expect(SCREEN_CALL_LIMITS.uploads_per_mount).toBe(20);
  });

  // Review P3-2 of PR 4227. Mutation (2026-12-10): read `opts.door.file` with no picker -> red.
  it("with no picker, door.file and door.download get door_refused, and no file is read", async () => {
    let reads = 0;
    const door: StudioDataDoor = { scope: "t", read: async () => [], run: async () => ({ ok: false }),
      file: async () => { reads += 1; return { name: "a", mime: "x", size: 1, bytes: new ArrayBuffer(1) }; } };
    const d = screenDispatcher({ door, navigate: () => undefined, activation: () => true, save: () => undefined });
    for (const method of ["door.file", "door.download"]) {
      await expect(d({ method, args: [REF] })).rejects.toMatchObject({ code: "door_refused", reason: NO_FILE_REASON });
    }
    expect(reads).toBe(0);
  });

  // Review P3-3 of PR 4227. Each level names one child twice, so the JSON of 40 levels holds a million million copies.
  // Mutations (2026-12-10): drop the cap of `jsonBytes` -> red, after a long freeze. Run `holdsBytes` first -> "comes first" red.
  it("refuses a small object with a huge JSON at once, and the size check comes first", async () => {
    let deep: unknown = { x: 1 };
    for (let i = 0; i < 40; i += 1) deep = { a: deep, b: deep };
    const d = screenDispatcher({ door: quickDoor(async () => []), navigate: () => undefined, ask: async () => ({}), picker: fakePicker().picker });
    const start = performance.now();
    expect(await codeOf(d({ method: "door.run", args: ["object:expense.create", { data: deep }] }))).toBe("limit_exceeded");
    expect(performance.now() - start).toBeLessThan(5_000);
    const both = { note: "x".repeat(2 * 1024 * 1024), photo: PNG };
    expect(await codeOf(d({ method: "door.run", args: ["object:expense.create", { data: both }] }))).toBe("limit_exceeded");
  });

  it("jsonBytes with a cap counts what it does with none, below the cap", () => {
    const rows = { list: Array.from({ length: 3000 }, (_, i) => i % 10), name: "Ünï\"", none: undefined, on: true, at: new Date(0) };
    expect(jsonBytes(rows, 1024 * 1024)).toBe(jsonBytes(rows));
    // The places of a list are no part of its JSON, so a long list of short values passes at its real length.
    const long = Array.from({ length: 300_000 }, () => 1);
    expect(jsonBytes(long, 1024 * 1024)).toBe(600_001);
    expect(jsonBytes(long, 600_000)).toBeGreaterThan(600_000);
  });

  it("with no picker, a pick gets door_refused", async () => {
    const d = screenDispatcher({ door: quickDoor(async () => []), navigate: () => undefined });
    await expect(d(pick({ object: "expense", field: "receipt" }))).rejects.toMatchObject({ code: "door_refused", reason: NO_PICKER_REASON });
  });

  it("waits pick_seconds for a pick, in the SDK and in the dispatcher", async () => {
    const { win, timeouts, posted } = runScreenSdk("n-pick", undefined, true, true);
    const cc = win.cc as { door: { pickFile: (o: unknown) => Promise<unknown>; file: (r: unknown) => Promise<unknown> } };
    void cc.door.pickFile({ object: "expense", field: "receipt", accept: "image/*", extra: new Uint8Array(2) }).catch(() => undefined);
    void cc.door.file({ ...REF, extra: 1 }).catch(() => undefined);
    expect(timeouts.map((t) => t.ms)).toEqual([300_000, 30_000]);
    // Only the named keys go up, so no method of the SDK takes bytes from the frame.
    expect(posted.map((m) => m.args)).toEqual([[{ object: "expense", field: "receipt", accept: "image/*" }], [REF]]);
    const { picker } = fakePicker(() => new Promise(() => undefined));
    const d = screenDispatcher({ door: quickDoor(async () => []), navigate: () => undefined, picker, limits: { pick_seconds: 0.01 } });
    expect(await codeOf(d(pick({ object: "expense", field: "receipt" })))).toBe("timeout");
  });

  it("door.run with a File is refused, and the ask handler never sees it", async () => {
    let asked = 0;
    const ask = async () => { asked += 1; return {}; };
    const d = screenDispatcher({ door: quickDoor(async () => []), navigate: () => undefined, ask, picker: fakePicker().picker });
    for (const body of [{ data: { photo: PNG } }, { data: { photo: new ArrayBuffer(1) } }, { data: { list: [new Blob([])] } }]) {
      await expect(d({ method: "door.run", args: ["object:expense.create", body] })).rejects.toMatchObject({ code: "door_refused", reason: BYTES_REASON });
    }
    expect(asked).toBe(0);
  });

  it("moves the buffers of a file answer to the frame", async () => {
    const sent: { m: Record<string, unknown>; t?: unknown }[] = [];
    const win = { postMessage: (m: Record<string, unknown>, _o: string, t?: unknown) => sent.push({ m, t }) } as unknown as Window;
    const frame = { contentWindow: win } as unknown as HTMLIFrameElement;
    const buf = new ArrayBuffer(3);
    const dispatcher = Object.assign(async () => new TransferAnswer({ bytes: buf }, [buf]), { dispose: () => undefined });
    const l = createBridgeListener({ slug: "s", nonce: "n", getFrame: () => frame, current: () => ({ dispatcher }) });
    l.onMessage({ source: win, data: { __ccsdk: true, id: "r1", method: "door.file", args: [], slug: "s", nonce: "n" } } as unknown as MessageEvent);
    await new Promise((r) => setTimeout(r, 1));
    expect(sent).toEqual([{ m: { __ccsdk: true, id: "r1", result: { bytes: buf } }, t: [buf] }]);
  });
});

// STU-FILE Q6. The parent saves a download from a `blob:` URL of its own origin, which carries no CSP sandbox and no
// nosniff. So the Blob is never of the type of the file. Mutation (2026-12-09): make the Blob of `file.mime` -> red.
describe("saveBytes (STU-FILE Q6)", () => {
  it("saves through a hidden link with download, from an octet-stream Blob", () => {
    const made: Blob[] = [];
    const clicked: { href: string; download: string }[] = [];
    const g = globalThis as unknown as Record<string, unknown>;
    const before = { document: g.document, create: URL.createObjectURL, revoke: URL.revokeObjectURL };
    URL.createObjectURL = ((b: Blob) => { made.push(b); return "blob:x/1"; }) as typeof URL.createObjectURL;
    URL.revokeObjectURL = (() => undefined) as typeof URL.revokeObjectURL;
    const link = { href: "", download: "", rel: "", style: {} as Record<string, string>, click() { clicked.push({ href: this.href, download: this.download }); }, remove() {} };
    g.document = { createElement: () => link, body: { appendChild: () => undefined } };
    try {
      saveBytes({ name: "proof.html", mime: "text/html", size: 3, bytes: new Uint8Array([60, 98, 62]).buffer });
    } finally {
      g.document = before.document;
      URL.createObjectURL = before.create;
      URL.revokeObjectURL = before.revoke;
    }
    expect(made.map((b) => b.type)).toEqual(["application/octet-stream"]);
    expect(clicked).toEqual([{ href: "blob:x/1", download: "proof.html" }]);
  });
});

// Verifier P2-2 (task 5775). A download needs the activation of a click, one runs at a time, and the frame keeps at
// most LIVE_DOWNLOADS blob URLs alive. Mutations (2026-12-09): drop the activation check -> "refuses a download with no
// click" turns red. Drop `downloading` -> "one download at a time" turns red. Drop the shift -> "bounds the live
// Blobs" turns red.
describe("door.download is bounded (STU-FILE Q6)", () => {
  const RID = "7d4c3b2a-1f0e-4d9c-8b7a-6f5e4d3c2b1a";
  const FID = "0b9f1c2e-6a4d-4e8f-9b1a-2c3d4e5f6a7b";
  const REF = { object: "expense", record: RID, field: "receipt", id: FID };
  const file = { name: "a.pdf", mime: "application/pdf", size: 1, bytes: new ArrayBuffer(1) };
  const picker: ScreenFilePicker = { pick: async () => null };

  it("refuses a download with no click, and reads nothing", async () => {
    let reads = 0;
    const door: StudioDataDoor = { scope: "t", read: async () => [], run: async () => ({ ok: false }), file: async () => { reads += 1; return file; } };
    const d = screenDispatcher({ door, navigate: () => undefined, picker, activation: () => false, save: () => undefined });
    await expect(d({ method: "door.download", args: [REF] })).rejects.toMatchObject({ code: "door_refused", reason: DOWNLOAD_CLICK_REASON });
    expect(reads).toBe(0);
  });

  it("runs one download at a time", async () => {
    let open: () => void = () => undefined;
    const door: StudioDataDoor = { scope: "t", read: async () => [], run: async () => ({ ok: false }),
      file: () => new Promise((r) => { open = () => r(file); }) };
    const d = screenDispatcher({ door, navigate: () => undefined, picker, activation: () => true, save: () => undefined, limits: { calls_per_second: 1000 } });
    const first = d({ method: "door.download", args: [REF] });
    expect(await codeOf(d({ method: "door.download", args: [REF] }))).toBe("runtime_busy");
    open();
    await expect(first).resolves.toBe(true);
    const again = d({ method: "door.download", args: [REF] });
    await new Promise((r) => setTimeout(r, 1));
    open();
    await expect(again).resolves.toBe(true);
  });

  it("bounds the live Blobs, and frees each one at dispose", async () => {
    const door: StudioDataDoor = { scope: "t", read: async () => [], run: async () => ({ ok: false }), file: async () => file };
    const freed: number[] = [];
    let n = 0;
    const d = screenDispatcher({ door, navigate: () => undefined, picker, activation: () => true, limits: { calls_per_second: 1000 },
      save: () => { const k = (n += 1); return () => freed.push(k); } });
    for (let i = 0; i < 3; i += 1) await d({ method: "door.download", args: [REF] });
    expect(LIVE_DOWNLOADS).toBe(2);
    expect(freed).toEqual([1]);
    d.dispose();
    expect(freed).toEqual([1, 2, 3]);
  });
});

// ── STU-MAPS MAPS-1a D2 and D4 (task 6291): the map lane and the credit opener ────────────────────────────────
//
// Mutations, each turns a named case red:
//   - take from the shared bucket for `maps.tile` -> "never takes from the shared bucket".
//   - drop a part check of `mapRequestOf` -> "a bad part gets door_refused, and no fetch runs".
//   - drop the answer cap, or give a boundary file the cap of a tile -> "caps each answer".
//   - cache a 404 -> "keeps only a 200 in the cache of the page".
//   - give the kit a rejection for a 429 -> "gives the kit the status".
//   - accept a URL in `maps.openCredit` -> "opens only the fixed href of one of the 4 credits".
const MAP_REPO = path.resolve(__dirname, "../../../../../../..");
const tileCall = (z: number, x: number, y: number) => ({ method: "maps.tile", args: [{ kind: "tile", z, x, y }] });
const bytesOf = (n: number) => new ArrayBuffer(n);

/** A dispatcher with the lane on, a fake fetch that counts its calls, and a cache of its own. */
function mapDispatcher(fetch: MapTransport, extra: Parameters<typeof screenDispatcher>[0] extends infer O ? Partial<O> : never = {}) {
  const calls: MapRequest[] = [];
  const d = screenDispatcher({
    door: quickDoor(async () => []),
    navigate: () => undefined,
    maps: true,
    mapCache: createMapCache(MAP_CACHE_BYTES),
    mapFetch: (r, s) => { calls.push(r); return fetch(r, s); },
    ...extra,
  });
  return { d, calls };
}

describe("cc.maps in the screen SDK (MAPS-1a D4)", () => {
  it("is absent off the fact, and the script is main's with the fact and no code-first fact", () => {
    const { slug, nonce, script } = MAIN_SDK;
    expect(buildScreenSdk({ slug, nonce, maps: true })).toBe(script);
    const off = runScreenSdk("n-m", undefined, true, false, false);
    expect(Object.keys(off.win.cc as object)).not.toContain("maps");
    expect(off.sdk).not.toMatch(/maps\.tile|openCredit|__SM_MAPS__/);
  });

  it("on the fact, cc.maps posts only the named keys of one request, and one string for a credit", () => {
    const on = runScreenSdk("n-m", undefined, true, false, true);
    const maps = (on.win.cc as { maps: Record<string, (...a: unknown[]) => Promise<unknown>> }).maps;
    expect(Object.keys(maps).sort()).toEqual(["openCredit", "tile"]);
    expect(Object.isFrozen(maps)).toBe(true);
    void maps.tile({ kind: "tile", z: 1, x: 0, y: 1, extra: "x", url: "https://evil.example" }).catch(() => undefined);
    const sent = on.posted[on.posted.length - 1] as { method: string; args: Record<string, unknown>[]; nonce: string };
    expect(sent.method).toBe("maps.tile");
    expect(sent.nonce).toBe("n-m");
    expect(Object.keys(sent.args[0]).sort()).toEqual(["ext", "kind", "name", "ratio", "stack", "start", "x", "y", "z"]);
    expect(sent.args[0]).toMatchObject({ kind: "tile", z: 1, x: 0, y: 1 });
    void maps.openCredit({ toString: () => "DataMeet" }).catch(() => undefined);
    expect((on.posted[on.posted.length - 1] as { args: unknown[] }).args).toEqual(["DataMeet"]);
    expect(on.sdk).not.toMatch(/__(SM|SF|CF)_[A-Z]+__/);
  });
});

describe("the map lane of the screen dispatcher (MAPS-1a D4)", () => {
  // D4 as written: the bucket of the lane (60 a second) is above the cap of a member at the gateway (1,200 a minute,
  // 20 a second). So the 429 of the gateway is the real limit, and the lane passes it to the kit.
  it("pins its limits as D4 writes them", () => {
    expect(SCREEN_CALL_LIMITS.map_calls_per_second).toBe(60);
    expect(SCREEN_CALL_LIMITS.map_calls_at_once).toBe(6);
    expect(SCREEN_CALL_LIMITS.map_calls_waiting).toBe(64);
    expect(SCREEN_CALL_LIMITS.map_fetches_per_window).toBe(3_000);
    expect(SCREEN_CALL_LIMITS.map_window_seconds).toBe(300);
    expect(SCREEN_CALL_LIMITS.map_tile_bytes).toBe(524_288);
    expect(SCREEN_CALL_LIMITS.map_boundary_bytes).toBe(1_048_576);
    expect(MAP_CACHE_BYTES).toBe(32 * 1024 * 1024);
  });

  it("is no method off the fact, and fetches nothing", async () => {
    let fetched = 0;
    const d = screenDispatcher({ door: quickDoor(async () => []), navigate: () => undefined, mapFetch: async () => { fetched += 1; return bytesOf(1); } });
    for (const call of [tileCall(0, 0, 0), { method: "maps.openCredit", args: ["DataMeet"] }]) {
      await expect(d(call)).rejects.toMatchObject({ code: "door_refused", reason: "A screen has no such method." });
    }
    expect(fetched).toBe(0);
  });

  it("never takes from the shared bucket of the door", async () => {
    const t = 1000;
    const { d } = mapDispatcher(async () => bytesOf(8), { now: () => t });
    // 60 map calls in one instant: the bucket of the lane.
    const map: string[] = [];
    for (let i = 0; i < 61; i++) map.push(await codeOf(d(tileCall(14, 10000 + i, 7000))));
    expect(map.filter((c) => c === "ok")).toHaveLength(60);
    expect(map[60]).toBe("runtime_busy");
    // The door still has its 20 calls in the same instant.
    const reads: string[] = [];
    for (let i = 0; i < 21; i++) reads.push(await codeOf(d(READ)));
    expect(reads.filter((c) => c === "ok")).toHaveLength(20);
    expect(reads[20]).toBe("runtime_busy");
  });

  it("a bad part gets door_refused, and no fetch runs", async () => {
    const { d, calls } = mapDispatcher(async () => bytesOf(8), { limits: { map_calls_per_second: 1e6, calls_per_second: 1e6 } });
    const bad: unknown[] = [
      null, "tile", [1, 2], {}, { kind: "file", name: "x" },
      { kind: "tile", z: 16, x: 0, y: 0 }, { kind: "tile", z: -1, x: 0, y: 0 }, { kind: "tile", z: 1.5, x: 0, y: 0 },
      { kind: "tile", z: "1", x: 0, y: 0 }, { kind: "tile", z: 1, x: 2, y: 0 }, { kind: "tile", z: 1, x: 0, y: -1 },
      { kind: "boundary", name: "../countries" }, { kind: "boundary", name: "districts" },
      { kind: "glyph", stack: "Comic Sans", start: 0 }, { kind: "glyph", stack: "Noto Sans Regular", start: 100 },
      { kind: "glyph", stack: "Noto Sans Regular", start: 65536 },
      { kind: "sprite", name: "evil", ratio: 1, ext: "json" }, { kind: "sprite", name: "light", ratio: 3, ext: "json" },
      { kind: "sprite", name: "light", ratio: 1, ext: "svg" },
    ];
    for (const raw of bad) {
      await expect(d({ method: "maps.tile", args: [raw] }), JSON.stringify(raw)).rejects.toMatchObject({ code: "door_refused", reason: MAP_REQUEST_REASON });
    }
    await expect(d({ method: "maps.tile", args: [{ kind: "tile", z: 0, x: 0, y: 0 }, "more"] })).rejects.toMatchObject({ code: "door_refused" });
    expect(calls).toEqual([]);
    // Each kind of the closed set goes through, with only its own keys.
    for (const ok of [
      { kind: "tile", z: 15, x: 32767, y: 0 }, { kind: "boundary", name: "india-outline" }, { kind: "boundary", name: "india-districts" },
      { kind: "glyph", stack: "Noto Sans Regular", start: 65280 }, { kind: "sprite", name: "dark", ratio: 2, ext: "png", z: 9 },
    ]) await expect(d({ method: "maps.tile", args: [ok] })).resolves.toBeInstanceOf(TransferAnswer);
    expect(calls).toEqual([
      { kind: "tile", z: 15, x: 32767, y: 0 }, { kind: "boundary", name: "india-outline" }, { kind: "boundary", name: "india-districts" },
      { kind: "glyph", stack: "Noto Sans Regular", start: 65280 }, { kind: "sprite", name: "dark", ratio: 2, ext: "png" },
    ]);
  });

  it("gives the kit the status of the BFF: the bytes of a 200 by transfer, a 204, a 404, a 400 and a 429 with its wait", async () => {
    const answers: Record<string, () => Promise<ArrayBuffer | null>> = {
      "1/0/0": async () => bytesOf(16),
      "1/0/1": async () => null,
      "1/1/0": async () => { throw new MapRequestError(404, "tile"); },
      "1/1/1": async () => { throw new MapRequestError(400, "tile"); },
      "2/0/0": async () => { throw new MapRequestError(429, "tile", 2000); },
      "2/0/1": async () => { throw new MapRequestError(503, "tile"); },
      "2/1/0": async () => { throw new TypeError("Failed to fetch"); },
    };
    const { d } = mapDispatcher(async (r) => answers[r.kind === "tile" ? `${r.z}/${r.x}/${r.y}` : ""]());
    const ok = (await d(tileCall(1, 0, 0))) as TransferAnswer;
    expect(ok).toBeInstanceOf(TransferAnswer);
    expect((ok.value as { status: number }).status).toBe(200);
    expect(((ok.value as { bytes: ArrayBuffer }).bytes).byteLength).toBe(16);
    expect(ok.transfer).toEqual([(ok.value as { bytes: ArrayBuffer }).bytes]);
    await expect(d(tileCall(1, 0, 1))).resolves.toEqual({ status: 204 });
    await expect(d(tileCall(1, 1, 0))).resolves.toEqual({ status: 404 });
    await expect(d(tileCall(1, 1, 1))).resolves.toEqual({ status: 400 });
    await expect(d(tileCall(2, 0, 0))).resolves.toEqual({ status: 429, retryAfterMs: 2000 });
    await expect(d(tileCall(2, 0, 1))).resolves.toEqual({ status: 503 });
    await expect(d(tileCall(2, 1, 0))).rejects.toMatchObject({ code: "door_refused", reason: MAP_FETCH_REASON });
  });

  it("caps each answer: 512 KiB for a tile, a glyph range and a sprite, and 1 MiB for a boundary file", async () => {
    const size: Record<string, number> = {};
    const { d } = mapDispatcher(async (r) => bytesOf(size[r.kind]));
    size.tile = SCREEN_CALL_LIMITS.map_tile_bytes + 1;
    expect(await codeOf(d(tileCall(3, 1, 1)))).toBe("limit_exceeded");
    size.glyph = SCREEN_CALL_LIMITS.map_tile_bytes + 1;
    expect(await codeOf(d({ method: "maps.tile", args: [{ kind: "glyph", stack: "Noto Sans Regular", start: 0 }] }))).toBe("limit_exceeded");
    size.boundary = 703_308;
    expect(await codeOf(d({ method: "maps.tile", args: [{ kind: "boundary", name: "countries" }] }))).toBe("ok");
    size.boundary = SCREEN_CALL_LIMITS.map_boundary_bytes + 1;
    expect(await codeOf(d({ method: "maps.tile", args: [{ kind: "boundary", name: "india-states" }] }))).toBe("limit_exceeded");
  });

  // The countries file of 11c is past the cap of a tile, so a boundary file has its own cap. Each built file, glyph
  // range and sprite of the repo fits its cap.
  it("each boundary file, glyph range and sprite of the repo fits the cap of its kind", () => {
    const data = path.join(MAP_REPO, "apps/services/gateway/gateway/maps/data");
    const sizes = Object.fromEntries(["india-outline", "india-states", "india-districts", "countries"].map((n) => [n, statSync(path.join(data, `${n}.geojson`)).size]));
    for (const [n, b] of Object.entries(sizes)) expect(b, n).toBeLessThanOrEqual(SCREEN_CALL_LIMITS.map_boundary_bytes);
    expect(sizes.countries).toBeGreaterThan(SCREEN_CALL_LIMITS.map_tile_bytes);
    const pub = path.join(MAP_REPO, "workbench/control_plane/public/maps");
    let largest = 0;
    const walk = (dir: string) => {
      for (const e of readdirSync(dir)) {
        const full = path.join(dir, e);
        if (statSync(full).isDirectory()) walk(full);
        else if (/\.(pbf|png|json)$/.test(e) && e !== "assets.json") largest = Math.max(largest, statSync(full).size);
      }
    };
    for (const sub of ["glyphs", "sprites"]) walk(path.join(pub, sub));
    expect(largest).toBeGreaterThan(0);
    expect(largest).toBeLessThanOrEqual(SCREEN_CALL_LIMITS.map_tile_bytes);
    expect(readFileSync(path.join(data, "countries.geojson")).byteLength).toBe(sizes.countries);
  });

  it("runs 6 calls at once, lets 64 wait, and gives the next one runtime_busy", async () => {
    const gates: (() => void)[] = [];
    let running = 0;
    let peak = 0;
    const { d } = mapDispatcher(
      () => new Promise((resolve) => {
        running += 1;
        peak = Math.max(peak, running);
        gates.push(() => { running -= 1; resolve(bytesOf(4)); });
      }),
      { limits: { map_calls_per_second: 1e6 } },
    );
    const all = Array.from({ length: 70 }, (_, i) => d(tileCall(14, i, 0)));
    expect(await codeOf(d(tileCall(14, 99, 0)))).toBe("runtime_busy");
    await new Promise((r) => setTimeout(r, 5));
    expect(gates).toHaveLength(6);
    while (gates.length) {
      gates.shift()?.();
      await new Promise((r) => setTimeout(r, 0));
    }
    await expect(Promise.all(all)).resolves.toHaveLength(70);
    expect(peak).toBe(6);
  });

  // Fix round 1 of the review. Mutations: count a hit of the cache -> the first half fails. Make the window a count for
  // the life of the frame -> the last line fails, and Try again could never recover the map.
  it("counts only the fetches, at most 3,000 in 5 minutes, and a frame that reached the cap recovers", async () => {
    let t = 1_000;
    const { d, calls } = mapDispatcher(async () => bytesOf(4), { now: () => t, limits: { map_calls_per_second: 1e9 } });
    // 4,000 asks for one tile: one fetch, and each other ask is a hit of the cache, which counts for nothing.
    for (let i = 0; i < 4_000; i++) await d(tileCall(0, 0, 0));
    expect(calls).toHaveLength(1);
    // 2,999 more fetches fill the window. The next fetch is refused, and a hit still answers.
    for (let i = 0; i < 2_999; i++) await d(tileCall(14, i, 1));
    expect(calls).toHaveLength(3_000);
    expect(await codeOf(d(tileCall(14, 5_000, 1)))).toBe("runtime_busy");
    expect(await codeOf(d(tileCall(0, 0, 0)))).toBe("ok");
    // Within the window the cap holds. When the old fetches age out, the frame fetches again.
    t += 299_000;
    expect(await codeOf(d(tileCall(14, 5_001, 1)))).toBe("runtime_busy");
    t += 1_001;
    expect(await codeOf(d(tileCall(14, 5_002, 1)))).toBe("ok");
  });

  it("keeps only a 200 in the cache of the page, which the frames of one page share", async () => {
    const cache = createMapCache(MAP_CACHE_BYTES);
    let n = 0;
    const fetch: MapTransport = async (r) => {
      n += 1;
      if (r.kind === "tile" && r.z === 2) throw new MapRequestError(404, "tile");
      return r.kind === "tile" && r.z === 3 ? null : new Uint8Array([1, 2, 3]).buffer;
    };
    const a = screenDispatcher({ door: quickDoor(async () => []), navigate: () => undefined, maps: true, mapCache: cache, mapFetch: fetch });
    const b = screenDispatcher({ door: quickDoor(async () => []), navigate: () => undefined, maps: true, mapCache: cache, mapFetch: fetch });
    const first = (await a(tileCall(1, 0, 0))) as TransferAnswer;
    // The frame takes the buffer that moved. The cache keeps its own copy.
    structuredClone(first.value, { transfer: first.transfer });
    const second = (await b(tileCall(1, 0, 0))) as TransferAnswer;
    expect(new Uint8Array((second.value as { bytes: ArrayBuffer }).bytes)).toEqual(new Uint8Array([1, 2, 3]));
    expect(n).toBe(1);
    // A 404 of a flag that is off, and a missing tile, go to the BFF each time.
    for (const dsp of [a, b]) {
      await dsp(tileCall(2, 0, 0));
      await dsp(tileCall(3, 0, 0));
    }
    expect(n).toBe(5);
    const small = createMapCache(10);
    small.set("a", bytesOf(6));
    small.set("b", bytesOf(6));
    expect(small.get("a")).toBeUndefined();
    expect(small.bytes).toBe(6);
  });

  // The 11c tile loader joins the asks of one page, so the ancestor ladder of a sparse source costs one lane call for
  // each z/x/y. A view of 12 tiles at zoom 14 over Dubai, where the file holds data at zoom 6 only: each missing tile
  // asks its ancestors up to 10 levels. With no join, that is 12 + 12 x 8 = 108 calls.
  it("counts the sparse ladder: each z/x/y of a view of 12 tiles at zoom 14 is one lane call", async () => {
    const { d } = mapDispatcher(async (r) => (r.kind === "tile" && r.z <= 6 ? bytesOf(8) : null), { limits: { map_calls_per_second: 1e6 } });
    const lane: MapTransport = async (request) => {
      const out = (await d({ method: "maps.tile", args: [request] })) as TransferAnswer | { status: number };
      return out instanceof TransferAnswer ? (out.value as { bytes: ArrayBuffer }).bytes : null;
    };
    const loader = createTileLoader((key, signal) => {
      const [z, x, y] = key.split("/").map(Number);
      return lane({ kind: "tile", z, x, y }, signal);
    });
    // Dubai at zoom 14: x 10708 to 10711, y 7016 to 7018. The four columns share 2 parents at zoom 13.
    const view: [number, number, number][] = [];
    for (let x = 10708; x <= 10711; x++) for (let y = 7016; y <= 7018; y++) view.push([14, x, y]);
    const ancestors = new Set<string>();
    await Promise.all(view.map(async ([z0, x0, y0]) => {
      if ((await loader.load(`${z0}/${x0}/${y0}`)) !== null) return;
      for (let up = 1; up <= 10; up++) {
        const [z, x, y] = [z0 - up, x0 >> up, y0 >> up];
        ancestors.add(`${z}/${x}/${y}`);
        if ((await loader.load(`${z}/${x}/${y}`)) !== null) return;
      }
    }));
    expect(view).toHaveLength(12);
    expect(loader.calls).toBe(12 + ancestors.size);
    expect(loader.calls).toBe(23);
  });
});

describe("the credit opener of a screen (MAPS-1a D2)", () => {
  it("opens only the fixed href of one of the 4 credits, with noopener, and only from a click", async () => {
    const opened: string[] = [];
    let active = true;
    const { d } = mapDispatcher(async () => null, { openUrl: (href) => opened.push(href), activation: () => active, limits: { calls_per_second: 1e6 } });
    expect(MAP_CREDITS.map((c) => c.name)).toEqual(["DataMeet", "Natural Earth", "Protomaps", "© OpenStreetMap"]);
    for (const c of MAP_CREDITS) await expect(d({ method: "maps.openCredit", args: [c.name] })).resolves.toBe(true);
    expect(opened).toEqual(MAP_CREDITS.map((c) => c.href));
    for (const bad of [["https://evil.example"], ["DataMeet "], [3], [], ["DataMeet", "https://evil.example"], [{ name: "DataMeet" }]]) {
      await expect(d({ method: "maps.openCredit", args: bad }), JSON.stringify(bad)).rejects.toMatchObject({ code: "door_refused", reason: CREDIT_REASON });
    }
    active = false;
    await expect(d({ method: "maps.openCredit", args: ["DataMeet"] })).rejects.toMatchObject({ code: "door_refused", reason: CREDIT_CLICK_REASON });
    expect(opened).toHaveLength(4);
  });

  it("the parent opens a new tab with noopener and noreferrer", () => {
    const open = vi.fn();
    vi.stubGlobal("window", { open });
    try {
      openNoOpener("https://www.openstreetmap.org/copyright");
    } finally {
      vi.unstubAllGlobals();
    }
    expect(open).toHaveBeenCalledWith("https://www.openstreetmap.org/copyright", "_blank", "noopener,noreferrer");
  });
});

// ── STU-MAPS MAPS-2 D6 (task 6250): the road route of a screen ───────────────────────────────────────────────
//
// Mutations run on 2026-12-13, each turns a named case red:
//   - drop the route fact from the marker (`maps ? MAPS_ROUTE_SDK`) -> "is absent off the route fact".
//   - send the whole point on (`request` -> `args[0]`) -> "sends only the two numbers of each point".
//   - take from the shared bucket for `maps.route` -> "has its own small bucket".
//   - drop `routing` -> "runs one route at a time".

describe("cc.maps.route in the screen SDK (MAPS-2 D6)", () => {
  it("is absent off the route fact, and the script with the maps fact is the script of MAPS-1a", () => {
    const tilesOnly = buildScreenSdk({ slug: "fixture", nonce: "n-r", codeFirst: true, maps: true });
    expect(buildScreenSdk({ slug: "fixture", nonce: "n-r", codeFirst: true, maps: true, mapsRoute: false })).toBe(tilesOnly);
    expect(tilesOnly).not.toMatch(/maps\.route|__SM_ROUTE__/);
    // The route fact does nothing without the maps fact, or without the code-first fact.
    expect(buildScreenSdk({ slug: "fixture", nonce: "n-r", codeFirst: true, mapsRoute: true }))
      .toBe(buildScreenSdk({ slug: "fixture", nonce: "n-r", codeFirst: true }));
    const { slug, nonce, script } = MAIN_SDK;
    expect(buildScreenSdk({ slug, nonce, maps: true, mapsRoute: true })).toBe(script);
    const off = runScreenSdk("n-r", undefined, true, false, true, false);
    expect(Object.keys((off.win.cc as { maps: object }).maps).sort()).toEqual(["openCredit", "tile"]);
  });

  it("on the route fact, cc.maps.route posts only points and profile", () => {
    const on = runScreenSdk("n-r", undefined, true, false, true, true);
    const maps = (on.win.cc as { maps: Record<string, (...a: unknown[]) => Promise<unknown>> }).maps;
    expect(Object.keys(maps).sort()).toEqual(["openCredit", "route", "tile"]);
    void maps.route({ points: [{ lat: 1, lng: 2 }], profile: "bike", url: "https://evil.example" }).catch(() => undefined);
    // Fix round 1: a route may wait in the slot of the parent, so its call has the longer limit.
    expect(on.timeouts[on.timeouts.length - 1].ms).toBe(SCREEN_CALL_LIMITS.route_seconds * 1000);
    const sent = on.posted[on.posted.length - 1] as { method: string; args: Record<string, unknown>[] };
    expect(sent.method).toBe("maps.route");
    expect(Object.keys(sent.args[0]).sort()).toEqual(["points", "profile"]);
    expect(on.sdk).not.toMatch(/__(SM|SF|CF)_[A-Z]+__/);
  });
});

describe("the route lane of the screen dispatcher (MAPS-2 D6)", () => {
  const A = { lat: 12.975601, lng: 77.606543 };
  const B = { lat: 12.950743, lng: 77.584777 };
  const RESULT = { distance_m: 4301, duration_s: 603, line: "a", bbox: [0, 0, 1, 1], legs: [], steps: [], provider: "openrouteservice", at: "t", attribution: "x" };
  const routeCall = (q: unknown) => ({ method: "maps.route", args: [q] });
  /** A door with a route that records each request and answers with `answer`. */
  function routeDoor(answer: () => Promise<unknown> = async () => RESULT) {
    const asked: unknown[] = [];
    const door: StudioDataDoor & RouteDoor = { ...quickDoor(async () => []), route: async (r: RouteRequest) => { asked.push(r); return (await answer()) as never; } };
    return { door, asked };
  }

  it("pins its limits", () => {
    expect(SCREEN_CALL_LIMITS.route_calls_per_second).toBe(2);
    expect(SCREEN_CALL_LIMITS.routes_per_mount).toBe(100);
  });

  it("is no method off the route fact, or with the route fact and no maps fact", async () => {
    const { door, asked } = routeDoor();
    for (const opts of [{ maps: true }, { mapsRoute: true }, {}]) {
      const d = screenDispatcher({ door, navigate: () => undefined, ...opts });
      await expect(d(routeCall({ points: [A, B] }))).rejects.toMatchObject({ code: "door_refused", reason: "A screen has no such method." });
    }
    expect(asked).toEqual([]);
  });

  it("sends only the two numbers of each point, at 6 decimals, and the profile", async () => {
    const { door, asked } = routeDoor();
    const d = screenDispatcher({ door, navigate: () => undefined, maps: true, mapsRoute: true });
    const named = { lat: 12.9756014, lng: 77.6065439, id: "r1", label: "Acme site, MG Road" };
    await expect(d(routeCall({ points: [named, B], profile: "walk" }))).resolves.toEqual(RESULT);
    expect(asked).toEqual([{ points: [{ lat: 12.975601, lng: 77.606544 }, B], profile: "walk" }]);
    expect(JSON.stringify(asked)).not.toMatch(/Acme|label|r1/);
  });

  it("a bad request gets door_refused with plain words, and the door is not asked", async () => {
    const { door, asked } = routeDoor();
    const d = screenDispatcher({ door, navigate: () => undefined, maps: true, mapsRoute: true, limits: { route_calls_per_second: 1e6 } });
    const bad: unknown[] = [
      null, "A to B", { points: [A] }, { points: Array(26).fill(A) }, { points: [A, { lat: 91, lng: 0 }] },
      { points: [A, { lat: "12", lng: 77 }] }, { points: [A, B], profile: "plane" }, { points: [A, null] },
    ];
    for (const q of bad) {
      await expect(d(routeCall(q)), JSON.stringify(q)).rejects.toMatchObject({ code: "door_refused", reason: ROUTE_REQUEST_REASON });
    }
    await expect(d({ method: "maps.route", args: [{ points: [A, B] }, "more"] })).rejects.toMatchObject({ code: "door_refused" });
    expect(asked).toEqual([]);
    expect(ROUTE_REQUEST_REASON).not.toMatch(/\b(actions?|args?|sources?|calls?|door|bridge|method|manifest|schema|sdk|handler|nonce)\b/i);
  });

  it("a door with no route refuses with plain words", async () => {
    const d = screenDispatcher({ door: quickDoor(async () => []), navigate: () => undefined, maps: true, mapsRoute: true });
    await expect(d(routeCall({ points: [A, B] }))).rejects.toMatchObject({ code: "door_refused", reason: NO_ROUTE_REASON });
  });

  it("keeps the plain sentence of a refusal of the gateway", async () => {
    const words = "This company has used all of its road routes for today. Try again tomorrow.";
    const { door } = routeDoor(async () => { throw Object.assign(new Error(words), { name: "MapRouteError", status: 429 }); });
    const d = screenDispatcher({ door, navigate: () => undefined, maps: true, mapsRoute: true });
    await expect(d(routeCall({ points: [A, B] }))).rejects.toMatchObject({ code: "door_refused", reason: words });
  });

  // Fix round 1 (P1). Mutations run on 2026-12-13: refuse a call while a route runs (`runtime_busy`) -> "two quick
  // asks give two answers". Keep the older waiter -> "a third ask replaces the waiter".
  /** A door whose routes end only when the test releases them, in order. */
  function heldDoor() {
    const asked: unknown[] = [];
    const releases: (() => void)[] = [];
    const door: StudioDataDoor & RouteDoor = {
      ...quickDoor(async () => []),
      route: (r: RouteRequest) => new Promise((resolve) => {
        asked.push(r);
        releases.push(() => resolve({ ...RESULT, profile: r.profile } as never));
      }),
    };
    const settle = () => new Promise((r) => setTimeout(r, 0));
    return { door, asked, releases, settle };
  }

  it("two quick asks give two answers: the second waits in the slot and runs next", async () => {
    const { door, asked, releases, settle } = heldDoor();
    const d = screenDispatcher({ door, navigate: () => undefined, maps: true, mapsRoute: true, limits: { route_calls_per_second: 1e6 } });
    const car = d(routeCall({ points: [A, B], profile: "car" }));
    const walk = d(routeCall({ points: [A, B], profile: "walk" }));
    await settle();
    expect(asked).toHaveLength(1);
    releases[0]();
    await expect(car).resolves.toMatchObject({ profile: "car" });
    await settle();
    expect(asked).toHaveLength(2);
    releases[1]();
    await expect(walk).resolves.toMatchObject({ profile: "walk" });
  });

  it("a third ask replaces the waiter, which gets plain words and spends nothing", async () => {
    const { door, asked, releases, settle } = heldDoor();
    const d = screenDispatcher({ door, navigate: () => undefined, maps: true, mapsRoute: true, limits: { route_calls_per_second: 1e6 } });
    const first = d(routeCall({ points: [A, B], profile: "car" }));
    const older = d(routeCall({ points: [A, B], profile: "bike" }));
    const newer = d(routeCall({ points: [A, B], profile: "walk" }));
    await expect(older).rejects.toMatchObject({ code: "door_refused", reason: ROUTE_REPLACED_REASON });
    expect(ROUTE_REPLACED_REASON).not.toMatch(/\b(actions?|args?|sources?|calls?|door|bridge|method|manifest|schema|sdk|handler|nonce)\b/i);
    releases[0]();
    await first;
    await settle();
    releases[1]();
    await expect(newer).resolves.toMatchObject({ profile: "walk" });
    expect((asked as { profile: string }[]).map((r) => r.profile)).toEqual(["car", "walk"]);
  });

  it("runs at most 100 routes for each mount, and gives each its own time limit", async () => {
    expect(SCREEN_CALL_LIMITS.route_seconds).toBe(45);
    const { door } = routeDoor();
    const d = screenDispatcher({ door, navigate: () => undefined, maps: true, mapsRoute: true, limits: { route_calls_per_second: 1e6, routes_per_mount: 3 } });
    for (let i = 0; i < 3; i++) expect(await codeOf(d(routeCall({ points: [A, B] })))).toBe("ok");
    expect(await codeOf(d(routeCall({ points: [A, B] })))).toBe("runtime_busy");
  });

  it("has its own small bucket, and never takes from the shared bucket of the door", async () => {
    const t = 1000;
    const { door } = routeDoor();
    const d = screenDispatcher({ door, navigate: () => undefined, maps: true, mapsRoute: true, now: () => t });
    expect(await codeOf(d(routeCall({ points: [A, B] })))).toBe("ok");
    expect(await codeOf(d(routeCall({ points: [A, B] })))).toBe("ok");
    expect(await codeOf(d(routeCall({ points: [A, B] })))).toBe("runtime_busy");
    const reads: string[] = [];
    for (let i = 0; i < 21; i++) reads.push(await codeOf(d(READ)));
    expect(reads.filter((c) => c === "ok")).toHaveLength(20);
  });

  it("the real door posts the route to the BFF, and the sample door answers a straight line with no fetch", async () => {
    const posted: { url: string; body: unknown }[] = [];
    const fetchImpl = (async (url: string, init?: RequestInit) => {
      posted.push({ url: String(url), body: JSON.parse(String(init?.body)) });
      return new Response(JSON.stringify(RESULT), { status: 200, headers: { "Content-Type": "application/json" } });
    }) as unknown as typeof fetch;
    const real = createRealDoor({ packageId: "123e4567-e89b-12d3-a456-426614174000", actions: [], fetchImpl });
    const d = screenDispatcher({ door: real, navigate: () => undefined, maps: true, mapsRoute: true });
    await expect(d(routeCall({ points: [A, B] }))).resolves.toMatchObject({ distance_m: 4301, provider: "openrouteservice" });
    expect(posted).toEqual([{ url: "/api/maps/route", body: { points: [A, B], profile: "car" } }]);
  });
});

// ── STU-MAPS MAPS-3b (task 6452): the place lookup of a screen ───────────────────────────────────────────────
//
// Mutations run on 2026-12-22, each turns a named case red:
//   - drop the place fact from the marker (`maps ? MAPS_PLACE_SDK`) -> "is absent off the place fact".
//   - ask for the route fact too (`route && opts.mapsPlace`) -> "does not need the route fact".
//   - send the whole request on (`request` -> `args[0]`) -> "sends only the text".
//   - take from the shared bucket for `maps.place` -> "has its own bucket".
//   - drop the count of the mount -> "has its own cap for each mount".

describe("cc.maps.place in the screen SDK (MAPS-3b D2)", () => {
  const sdk = (over: object) => buildScreenSdk({ slug: "fixture", nonce: "n-p", codeFirst: true, ...over });

  it("is absent off the place fact, and the script is the script of before", () => {
    for (const base of [{ maps: true }, { maps: true, mapsRoute: true }, {}, { mapsPlace: true }]) {
      const off = sdk({ ...base, ...("maps" in base ? { mapsPlace: false } : {}) });
      expect(off).not.toMatch(/maps\.place|place:|__SM_/);
    }
    expect(sdk({ mapsPlace: true })).toBe(sdk({}));
    const { slug, nonce, script } = MAIN_SDK;
    expect(buildScreenSdk({ slug, nonce, maps: true, mapsRoute: true, mapsPlace: true })).toBe(script);
    // On, the script is the off script plus the one method, and nothing else moves.
    const method = /,\n        place: function \(r\) \{[^\n]*\}/;
    for (const base of [{ maps: true }, { maps: true, mapsRoute: true }]) {
      const on = sdk({ ...base, mapsPlace: true });
      expect(on).toMatch(method);
      expect(on.replace(method, "")).toBe(sdk(base));
    }
    const off = runScreenSdk("n-p", undefined, true, false, true, true, false);
    expect(Object.keys((off.win.cc as { maps: object }).maps).sort()).toEqual(["openCredit", "route", "tile"]);
  });

  it("does not need the route fact, and posts only the text", () => {
    const on = runScreenSdk("n-p", undefined, true, false, true, false, true);
    const maps = (on.win.cc as { maps: Record<string, (...a: unknown[]) => Promise<unknown>> }).maps;
    expect(Object.keys(maps).sort()).toEqual(["openCredit", "place", "tile"]);
    void maps.place({ q: "Pune", url: "https://evil.example" }).catch(() => undefined);
    const sent = on.posted[on.posted.length - 1] as { method: string; args: Record<string, unknown>[] };
    expect(sent.method).toBe("maps.place");
    expect(sent.args.map((a) => ({ ...a }))).toEqual([{ q: "Pune" }]);
  });
});

describe("the place lane of the screen dispatcher (MAPS-3b D3)", () => {
  const PLACE = {
    lat: 18.51957, lng: 73.85535, label: "Pune, Maharashtra", road: null, area: null, city: "Pune", state: "Maharashtra", postcode: null,
    country: "IN", kind: "city", provider: "table", at: "2026-12-22T10:00:00Z", approximate: true, attribution: "Places: GeoNames (CC BY 4.0)",
  };
  const ANSWER = { matches: [PLACE], exact: true, country_named: false, names: ["pune"], longer: [] };
  const placeCall = (r: unknown) => ({ method: "maps.place", args: [r] });
  function placeDoor(answer: () => Promise<unknown> = async () => ANSWER) {
    const asked: unknown[] = [];
    const door: StudioDataDoor & RouteDoor & PlaceDoor = { ...quickDoor(async () => []), place: async (r) => { asked.push(r); return (await answer()) as never; } };
    return { door, asked };
  }
  const ON = { navigate: () => undefined, maps: true, mapsPlace: true };

  it("pins its limits", () => {
    expect(SCREEN_CALL_LIMITS.place_calls_per_second).toBe(2);
    expect(SCREEN_CALL_LIMITS.places_per_mount).toBe(300);
  });

  it("is no method off the place fact, or with no maps fact", async () => {
    const { door, asked } = placeDoor();
    for (const opts of [{ maps: true, mapsRoute: true }, { mapsPlace: true }, {}]) {
      const d = screenDispatcher({ door, navigate: () => undefined, ...opts });
      await expect(d(placeCall({ q: "Pune" }))).rejects.toMatchObject({ code: "door_refused", reason: "A screen has no such method." });
    }
    expect(asked).toEqual([]);
  });

  it("sends only the text, and gives the answer back", async () => {
    const { door, asked } = placeDoor();
    const d = screenDispatcher({ door, ...ON });
    await expect(d(placeCall({ q: "  Pune ", org: "other", lat: 1 }))).resolves.toEqual(ANSWER);
    expect(asked).toEqual([{ q: "Pune" }]);
  });

  it("a bad request gets door_refused with plain words, and the door is not asked", async () => {
    const { door, asked } = placeDoor();
    const d = screenDispatcher({ door, ...ON, limits: { place_calls_per_second: 1e6 } });
    for (const r of [null, "Pune", { q: "" }, { q: "a\nb" }, { q: "x".repeat(201) }, { q: 560066 }]) {
      await expect(d(placeCall(r)), JSON.stringify(r)).rejects.toMatchObject({ code: "door_refused", reason: PLACE_WORDS.bad });
    }
    await expect(d({ method: "maps.place", args: [{ q: "Pune" }, 1] })).rejects.toMatchObject({ code: "door_refused" });
    expect(asked).toEqual([]);
  });

  it("a door with no place refuses with plain words, and a refusal of the gateway keeps its sentence", async () => {
    const none = screenDispatcher({ door: quickDoor(async () => []), ...ON });
    await expect(none(placeCall({ q: "Pune" }))).rejects.toMatchObject({ code: "door_refused", reason: PLACE_WORDS.noPlace });
    const words = "You asked for many places in a short time. Wait a minute, then try again.";
    const { door } = placeDoor(async () => { throw Object.assign(new Error(words), { status: 429 }); });
    await expect(screenDispatcher({ door, ...ON })(placeCall({ q: "Pune" }))).rejects.toMatchObject({ code: "door_refused", reason: words });
  });

  it("has its own bucket: it takes nothing from the 20 calls a second of the door, and nothing from the routes", async () => {
    const t = 1000;
    const { door } = placeDoor();
    door.route = async () => ({}) as never;
    const d = screenDispatcher({ door, ...ON, mapsRoute: true, now: () => t });
    const got: string[] = [];
    for (let i = 0; i < 3; i++) got.push(await codeOf(d(placeCall({ q: "Pune" }))));
    expect(got).toEqual(["ok", "ok", "runtime_busy"]);
    const route = { method: "maps.route", args: [{ points: [{ lat: 1, lng: 2 }, { lat: 3, lng: 4 }] }] };
    expect([await codeOf(d(route)), await codeOf(d(route))]).toEqual(["ok", "ok"]);
    const reads: string[] = [];
    for (let i = 0; i < 21; i++) reads.push(await codeOf(d(READ)));
    expect(reads.filter((c) => c === "ok")).toHaveLength(20);
  });

  it("has its own cap for each mount", async () => {
    const { door, asked } = placeDoor();
    const d = screenDispatcher({ door, ...ON, limits: { place_calls_per_second: 1e6, places_per_mount: 3 } });
    for (let i = 0; i < 3; i++) expect(await codeOf(d(placeCall({ q: "Pune" })))).toBe("ok");
    expect(await codeOf(d(placeCall({ q: "Pune" })))).toBe("runtime_busy");
    expect(asked).toHaveLength(3);
  });

  it("the real door posts the text to the BFF, in the body only", async () => {
    const posted: { url: string; body: unknown }[] = [];
    const fetchImpl = (async (url: string, init?: RequestInit) => {
      posted.push({ url: String(url), body: JSON.parse(String(init?.body)) });
      return new Response(JSON.stringify(ANSWER), { status: 200, headers: { "Content-Type": "application/json" } });
    }) as unknown as typeof fetch;
    const real = createRealDoor({ packageId: "123e4567-e89b-12d3-a456-426614174000", actions: [], fetchImpl });
    await expect(screenDispatcher({ door: real, ...ON })(placeCall({ q: "Pune" }))).resolves.toEqual(ANSWER);
    expect(posted).toEqual([{ url: "/api/maps/place", body: { q: "Pune" } }]);
  });
});
