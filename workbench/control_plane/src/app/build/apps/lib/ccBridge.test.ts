import vm from "node:vm";

import { describe, expect, it } from "vitest";

import { STUDIO_CODE_ERRORS } from "@/lib/studio/codeErrors";
import { BEAT_EVERY_MS } from "@/lib/studio/frameWatch";
import { type Row, type ScreenSdkHost, type StudioDataDoor, type StudioSource, withMeta } from "@/lib/studio/dataDoor";
import { DoorReadError } from "@/lib/studio/realDoor";

import {
  AI_ARGS_REASON,
  AI_CALL_SECONDS,
  AI_CLICK_REASON,
  AI_MODEL_REASON,
  APP_METHOD_NAMES,
  BATCH_CAP_REASON,
  BATCH_CLICK_REASON,
  BridgeCallError,
  CLICK_WINDOW_MS,
  CORE_CLICK_REASON,
  RECORD_WRITES,
  parentActivation,
  CURSOR_REASON,
  FILE_ARGS_REASON,
  FILE_CALL_SECONDS,
  FILE_CLICK_REASON,
  FILE_EMPTY_REASON,
  FILE_MAX_BYTES,
  FILE_NAME_REASON,
  FILE_SIZE_REASON,
  SDK_OFF_REASON,
  makeCursor,
  NO_ASK_REASON,
  SCREEN_CALL_LIMITS,
  runSeconds,
  type ScreenAskHandler,
  acceptsBridgeMessage,
  acceptsFrameLeft,
  bridgeErrorReply,
  buildAppSrcDoc,
  buildScreenSdk,
  createBridgeListener,
  extractCcIconNames,
  newBridgeNonce,
  readQueue,
  refusalText,
  screenDispatcher,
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

  it("is written into the SDK, which sends it and takes replies only from its parent", () => {
    const doc = buildAppSrcDoc("<html><head></head><body></body></html>", {
      slug: "demo",
      mode: "live",
      nonce: "abc123",
    });
    expect(doc).toContain('var NONCE = "abc123";');
    expect(doc).not.toContain("__NONCE__");
    expect(doc).toMatch(/slug: SLUG, mode: MODE, nonce: NONCE/);
    expect(doc).toContain("if (ev.source !== parent) return;");
  });

  it("keeps a `$` in a value as it is", () => {
    const doc = buildAppSrcDoc("<head></head>", { slug: "a$&b", mode: "live", nonce: "n$'1" });
    expect(doc).toContain('var SLUG = "a$&b";');
    expect(doc).toContain(`var NONCE = "n$'1";`);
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
function runScreenSdk(nonce = "n-screen", env: { now?: () => number; navigator?: unknown } = {}) {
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
    // STU-CF-R3 A2: a test may give the frame its clock and its `navigator`.
    Date: env.now ? { now: env.now } : Date,
    ...(env.navigator !== undefined ? { navigator: env.navigator } : {}),
    Promise,
    Object,
    Error,
    String,
    Element,
  };
  const sdk = buildScreenSdk({ slug: "fixture", nonce });
  const code = sdk.replace(/^\s*<script>/, "").replace(/<\/script>\s*$/, "");
  vm.runInNewContext(code, box);
  const reply = (data: Record<string, unknown>) => listeners.message?.forEach((fn) => fn({ source: parent, data }));
  /** Run more code in the realm of the frame, as screen code runs after the SDK. */
  const screen = (src: string) => vm.runInNewContext(src, box);
  const node = (link: unknown = null, href: string | null = null) => nodeOf(Element, link, href);
  return { posted, win, docListeners, listeners, reply, sdk, removed, script, box, screen, parent, beats, intervals, node, timeouts };
}

describe("the screen SDK (L1a D4, D5)", () => {
  it("has door and the reads of STU-CF-R3, with no nav method and no App Runtime method (L1b D7)", () => {
    const { win, sdk } = runScreenSdk();
    const cc = win.cc as Record<string, Record<string, unknown>>;
    expect(Object.keys(cc)).toEqual(["door", "me", "data", "ai", "records", "rendered"]);
    // STU-CF-R3 C: `ai` holds `complete` only.
    expect(Object.keys(cc.ai)).toEqual(["complete"]);
    const records = cc.records as Record<string, Record<string, unknown>>;
    expect(Object.keys(records)).toEqual(["deals", "companies", "contacts", "tasks", "calendar"]);
    // The calendar has a list only: no calendar create, and no get (STU-CF-R3 choice 7).
    expect(Object.keys(records.calendar)).toEqual(["list"]);
    // STU-CF-R3 B2: a deal, a company and a contact add an update, and a task adds a create too.
    expect(Object.keys(records.deals)).toEqual(["list", "get", "update"]);
    expect(Object.keys(records.companies)).toEqual(["list", "get", "update"]);
    expect(Object.keys(records.contacts)).toEqual(["list", "get", "update"]);
    expect(Object.keys(records.tasks)).toEqual(["list", "get", "update", "create"]);
    // STU-L1c D2: `door.read` and `door.run`, and no other method.
    expect(Object.keys(cc.door)).toEqual(["read", "run"]);
    expect(cc.nav).toBeUndefined();
    expect(win.__ccTest).toBeUndefined();
    for (const m of APP_METHOD_NAMES) expect(sdk).not.toContain(`"${m}"`);
    expect(sdk).not.toMatch(/storage|ai\.complete|tools\.call|user\.me|__ccTest/);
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
    await expect(q).rejects.toMatchObject({ code: "door_refused", reason: "Not open.", message: STUDIO_CODE_ERRORS.door_refused });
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
    // STU-CF-R3 A2: each call also holds the click mark `act`, and a `door.run` sends it false.
    expect(Object.keys(runs[0]).sort()).toEqual(["__ccsdk", "act", "args", "id", "method", "mode", "nonce", "slug"]);
    expect(runs.map((m) => m.act)).toEqual([false, false]);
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
    await expect(run).rejects.toMatchObject({ code: "timeout", message: STUDIO_CODE_ERRORS.timeout });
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


// STU-CF-R3 A1 and B1 (task 5549, `ai_studio.md` §14 Group R3). Mutations, each turns a named case red:
//   - `me` answers the identity that the frame sent -> "never takes an identity from the frame".
//   - skip the hash check of `readCursor` -> "refuses a cursor of another filter".
//   - drop the `viewer()` check of a method -> "with no host, each new method gets the fixed refusal".
describe("the screen SDK reads (STU-CF-R3)", () => {
  const VIEWER = { name: "Ana", email: "ana@acme.test", role: "employee", org_name: "Acme" };
  const host = (me: ScreenSdkHost["me"] = async () => VIEWER, core?: ScreenSdkHost["core"]): ScreenSdkHost => ({
    me, core: core ?? (async () => ({ result: { rows: [] }, truncated: false })),
  });
  /** A door over 120 records, with the total of the store on each page. */
  const pagedDoor = (seen: StudioSource[] = []): StudioDataDoor => quickDoor(async (source) => {
    seen.push(source);
    const args = (source.args ?? {}) as { limit: number; offset: number };
    if (source.action.endsWith(".get")) return [{ id: String((source.args as { id: string }).id), title: "One" }];
    const rows = Array.from({ length: 120 }, (_, i) => ({ id: `r${i}` })).slice(args.offset, args.offset + args.limit);
    return withMeta(rows, { total: 120 });
  });

  it("me answers the session viewer with four keys and no id", async () => {
    const d = screenDispatcher({ door: quickDoor(async () => []), navigate: () => undefined, sdk: host() });
    const me = await d({ method: "me", args: [] }) as Record<string, unknown>;
    expect(me).toEqual(VIEWER);
    expect(Object.keys(me).filter((k) => /id$/i.test(k))).toEqual([]);
  });

  it("never takes an identity from the frame", async () => {
    const d = screenDispatcher({ door: quickDoor(async () => []), navigate: () => undefined, sdk: host() });
    const forged = { name: "Boss", email: "boss@acme.test", role: "owner", org_name: "Other", organization_id: "x" };
    expect(await d({ method: "me", args: [forged] })).toEqual(VIEWER);
  });

  it("with no host, each new method gets the fixed refusal and reads nothing", async () => {
    let reads = 0;
    const d = screenDispatcher({ door: quickDoor(async () => { reads += 1; return []; }), navigate: () => undefined });
    const off = screenDispatcher({ door: quickDoor(async () => { reads += 1; return []; }), navigate: () => undefined, sdk: host(async () => null) });
    for (const x of [d, off]) {
      for (const call of [
        { method: "me", args: [] }, { method: "data.list", args: ["visit"] }, { method: "data.get", args: ["visit", "v1"] },
        { method: "records.list", args: ["deals"] }, { method: "records.get", args: ["tasks", "t1"] },
      ]) {
        await expect(x(call)).rejects.toMatchObject({ code: "door_refused", reason: SDK_OFF_REASON });
      }
    }
    expect(reads).toBe(0);
    // `cc.door` acts as before.
    expect(await d(READ)).toEqual([]);
  });

  it("pages a list of 120 records with a limit of 50 in 3 pages with a total of 120", async () => {
    const seen: StudioSource[] = [];
    const d = screenDispatcher({ door: pagedDoor(seen), navigate: () => undefined, sdk: host() });
    type Page = { rows: Row[]; total: number | null; atLeast: number | null; next: string | null };
    const where = [{ field: "status", op: "eq", value: "Open" }];
    const order = { field: "title", dir: "asc" };
    const pages: Page[] = [];
    let cursor: string | null = null;
    do {
      const page = await d({ method: "data.list", args: ["visit", { where, order, limit: 50, ...(cursor ? { cursor } : {}) }] }) as Page;
      pages.push(page);
      cursor = page.next;
    } while (cursor && pages.length < 5);
    expect(pages.map((p) => p.rows.length)).toEqual([50, 50, 20]);
    expect(pages.map((p) => p.total)).toEqual([120, 120, 120]);
    expect(pages[2].next).toBeNull();
    expect(new Set(pages.flatMap((p) => p.rows.map((r) => r.id))).size).toBe(120);
    expect(seen.map((s) => s.args)).toEqual([0, 50, 100].map((offset) => ({ limit: 50, offset, filter: where, sort: order })));
    // The cursor is opaque: it names no offset as a plain number.
    expect(pages[0].next).not.toMatch(/^[0-9]+$/);
  });

  it("refuses a cursor of another filter", async () => {
    const d = screenDispatcher({ door: pagedDoor(), navigate: () => undefined, sdk: host() });
    const first = await d({ method: "data.list", args: ["visit", { where: [{ field: "a", op: "eq", value: 1 }], limit: 50 }] }) as { next: string };
    await expect(d({ method: "data.list", args: ["visit", { where: [{ field: "a", op: "eq", value: 2 }], cursor: first.next }] }))
      .rejects.toMatchObject({ code: "door_refused", reason: CURSOR_REASON });
    await expect(d({ method: "data.list", args: ["other", { where: [{ field: "a", op: "eq", value: 1 }], cursor: first.next }] }))
      .rejects.toMatchObject({ code: "door_refused", reason: CURSOR_REASON });
    // A cursor that names its own offset, made with another key, is refused too.
    const forged = makeCursor("guess", "visit", [{ field: "a", op: "eq", value: 1 }], undefined, 9000);
    await expect(d({ method: "data.list", args: ["visit", { where: [{ field: "a", op: "eq", value: 1 }], cursor: forged }] }))
      .rejects.toMatchObject({ code: "door_refused", reason: CURSOR_REASON });
    await expect(d({ method: "data.list", args: ["visit", { cursor: "not-a-cursor" }] }))
      .rejects.toMatchObject({ code: "door_refused" });
  });

  it("cuts a limit of 101 to 100, and refuses a key that is not of a list", async () => {
    const seen: StudioSource[] = [];
    const d = screenDispatcher({ door: pagedDoor(seen), navigate: () => undefined, sdk: host() });
    const page = await d({ method: "data.list", args: ["visit", { limit: 101 }] }) as { rows: Row[]; next: string };
    expect(page.rows).toHaveLength(100);
    expect(seen[0].args).toEqual({ limit: 100, offset: 0 });
    await expect(d({ method: "data.list", args: ["visit", { offset: 10 }] })).rejects.toMatchObject({ code: "door_refused" });
    await expect(d({ method: "data.list", args: ["Visit!"] })).rejects.toMatchObject({ code: "door_refused" });
  });

  it("gets one record of an object, or null", async () => {
    const d = screenDispatcher({ door: pagedDoor(), navigate: () => undefined, sdk: host() });
    expect(await d({ method: "data.get", args: ["visit", "v1"] })).toEqual({ id: "v1", title: "One" });
    const none = screenDispatcher({ door: quickDoor(async () => []), navigate: () => undefined, sdk: host() });
    expect(await none({ method: "data.get", args: ["visit", "v1"] })).toBeNull();
  });

  it("reads a core record as the viewer through the host, and names the path key of a get", async () => {
    const calls: [string, Record<string, unknown>][] = [];
    const core: ScreenSdkHost["core"] = async (uses, args) => { calls.push([uses, args]); return { result: { rows: [{ id: "d1" }] }, truncated: false }; };
    const d = screenDispatcher({ door: quickDoor(async () => []), navigate: () => undefined, sdk: host(undefined, core) });
    expect(await d({ method: "records.list", args: ["deals", { owner: "me" }] })).toEqual({ result: { rows: [{ id: "d1" }] }, truncated: false });
    await d({ method: "records.get", args: ["companies", "c1"] });
    await d({ method: "records.get", args: ["tasks", "t1"] });
    await d({ method: "records.list", args: ["calendar", { from: "2026-12-01", to: "2026-12-31" }] });
    expect(calls).toEqual([
      ["core:crm.deals.list", { owner: "me" }],
      ["core:crm.companies.get", { record_id: "c1" }],
      ["core:projects.tasks.get", { task_id: "t1" }],
      ["core:projects.calendar.list", { from: "2026-12-01", to: "2026-12-31" }],
    ]);
  });

  it("has no calendar get and no other kind", async () => {
    const d = screenDispatcher({ door: quickDoor(async () => []), navigate: () => undefined, sdk: host() });
    await expect(d({ method: "records.get", args: ["calendar", "e1"] })).rejects.toMatchObject({ code: "door_refused" });
    await expect(d({ method: "records.list", args: ["leads"] })).rejects.toMatchObject({ code: "door_refused" });
    await expect(d({ method: "records.list", args: ["__proto__"] })).rejects.toMatchObject({ code: "door_refused" });
  });

  it("the frame posts the new methods on the nonce channel", async () => {
    const { win, posted } = runScreenSdk("n-r3");
    const cc = win.cc as {
      me(): Promise<unknown>;
      data(o: string): { list(q?: unknown): Promise<unknown>; get(id: string): Promise<unknown> };
      records: { deals: { list(a?: unknown): Promise<unknown>; get(id: string): Promise<unknown> } };
    };
    void cc.me();
    void cc.data("visit").list({ limit: 5 });
    void cc.data("visit").get("v1");
    void cc.records.deals.list({ owner: "me" });
    void cc.records.deals.get("d1");
    expect(posted.map((m) => [m.method, m.args, m.nonce])).toEqual([
      ["me", [], "n-r3"],
      ["data.list", ["visit", { limit: 5 }], "n-r3"],
      ["data.get", ["visit", "v1"], "n-r3"],
      ["records.list", ["deals", { owner: "me" }], "n-r3"],
      ["records.get", ["deals", "d1"], "n-r3"],
    ]);
  });
});

// STU-CF-R3 A2 (task 5549, `ai_studio.md` §14 Group R3, choice 3). Mutations, each turns a named case red:
//   - `clicked` answers true with no `act` -> "no click opens the card".
//   - drop the parent activation check -> "a frame mark with no activation of the parent opens the card".
//   - drop the 50 cap -> "a batch of 51 is refused with the fixed text".
//   - drop the `viewer()` check of a write -> "with the org off, a write gets the fixed refusal".
//   - post `act: true` at each call of the frame -> "the frame marks only a write in a trusted click".
describe("the screen writes (STU-CF-R3 A2)", () => {
  const VIEWER = { name: "Ana", email: "ana@acme.test", role: "employee", org_name: "Acme" };
  type Op = { object: string; verb: string; id?: string; data?: Record<string, unknown> };
  function rig(opts: { on?: boolean; active?: boolean; fails?: unknown } = {}) {
    const writes: Op[][] = [];
    const asks: { action: string; args: Record<string, unknown> }[] = [];
    const host: ScreenSdkHost = {
      me: async () => (opts.on === false ? null : VIEWER),
      core: async () => ({ result: null, truncated: false }),
      write: async (ops) => {
        writes.push(ops.map((o) => ({ ...o })));
        if (opts.fails) throw opts.fails;
        return { writes: ops.map((o, i) => ({ object: o.object, op: o.verb, id: o.id ?? `new${i}` })) };
      },
    };
    const ask: ScreenAskHandler = async (action, args) => {
      asks.push({ action, args });
      return { ok: true, data: { record: { id: "card1" } } };
    };
    const d = screenDispatcher({
      door: quickDoor(async () => []), navigate: () => undefined, sdk: host, ask,
      activation: () => opts.active !== false,
    });
    return { d, writes, asks };
  }
  const updates = (n: number) => Array.from({ length: n }, (_, i) => ({ op: "update", id: `r${i}`, values: { status: "Approved" } }));

  it("a click in the window writes at once with no card", async () => {
    const r = rig();
    const out = await r.d({ method: "data.update", args: ["visit", "v1", { status: "Approved" }], act: true });
    expect(out).toEqual({ ok: true, id: "v1", direct: true });
    expect(r.writes).toEqual([[{ object: "visit", verb: "update", id: "v1", data: { status: "Approved" } }]]);
    expect(r.asks).toEqual([]);
    await r.d({ method: "data.create", args: ["visit", { site: "A" }], act: true });
    await r.d({ method: "data.remove", args: ["visit", "v2"], act: true });
    expect(r.writes.slice(1)).toEqual([[{ object: "visit", verb: "create", data: { site: "A" } }], [{ object: "visit", verb: "delete", id: "v2" }]]);
  });

  it("no click opens the card, and counts in the asks of the mount", async () => {
    const r = rig();
    const out = await r.d({ method: "data.update", args: ["visit", "v1", { status: "Approved" }] });
    expect(out).toEqual({ ok: true, id: "card1", direct: false });
    expect(r.asks).toEqual([{ action: "object:visit.update", args: { id: "v1", data: { status: "Approved" } } }]);
    expect(r.writes).toEqual([]);
    await r.d({ method: "data.remove", args: ["visit", "v2"], act: false });
    expect(r.asks[1]).toEqual({ action: "object:visit.delete", args: { id: "v2" } });
    for (let i = 2; i < SCREEN_CALL_LIMITS.asks_per_mount; i += 1) await r.d({ method: "data.create", args: ["visit", {}] });
    expect(await codeOf(r.d({ method: "data.create", args: ["visit", {}] }))).toBe("runtime_busy");
    expect(r.asks).toHaveLength(5);
  });

  it("a frame mark with no activation of the parent opens the card", async () => {
    const r = rig({ active: false });
    await r.d({ method: "data.update", args: ["visit", "v1", {}], act: true });
    expect(r.writes).toEqual([]);
    expect(r.asks).toHaveLength(1);
  });

  it("with the org off, a write gets the fixed refusal, and door.run keeps the card and its cap", async () => {
    const r = rig({ on: false });
    for (const call of [
      { method: "data.update", args: ["visit", "v1", {}], act: true },
      { method: "data.create", args: ["visit", {}] },
      { method: "data.batch", args: ["visit", updates(2)], act: true },
    ]) {
      await expect(r.d(call)).rejects.toMatchObject({ code: "door_refused", reason: SDK_OFF_REASON });
    }
    expect(r.writes).toEqual([]);
    expect(r.asks).toEqual([]);
    // `door.run` is as before R3: a card, with `act` too, and the sixth of one mount is busy.
    for (let i = 0; i < SCREEN_CALL_LIMITS.asks_per_mount; i += 1) {
      await r.d({ method: "door.run", args: ["object:visit.create", { data: {} }], act: true });
    }
    expect(r.asks).toHaveLength(5);
    expect(await codeOf(r.d({ method: "door.run", args: ["object:visit.create", { data: {} }], act: true }))).toBe("runtime_busy");
    expect(r.writes).toEqual([]);
  });

  it("door.run never writes direct, also with the org on and a click", async () => {
    const r = rig();
    await r.d({ method: "door.run", args: ["object:visit.update", { id: "v1", data: {} }], act: true });
    expect(r.writes).toEqual([]);
    expect(r.asks).toHaveLength(1);
  });

  it("a batch of 20 in a click is ONE write of the host, in order", async () => {
    const r = rig();
    const out = await r.d({ method: "data.batch", args: ["visit", updates(20)], act: true }) as { ok: boolean; writes: unknown[] };
    expect(r.writes).toHaveLength(1);
    expect(r.writes[0]).toEqual(updates(20).map((u) => ({ object: "visit", verb: "update", id: u.id, data: u.values })));
    expect(out.ok).toBe(true);
    expect(out.writes).toHaveLength(20);
    expect(r.asks).toEqual([]);
  });

  it("a batch of 51 is refused with the fixed text, and a batch with no click too", async () => {
    const r = rig();
    await expect(r.d({ method: "data.batch", args: ["visit", updates(51)], act: true }))
      .rejects.toMatchObject({ code: "door_refused", reason: BATCH_CAP_REASON });
    await expect(r.d({ method: "data.batch", args: ["visit", updates(2)] }))
      .rejects.toMatchObject({ code: "door_refused", reason: BATCH_CLICK_REASON });
    expect(r.writes).toEqual([]);
    expect(r.asks).toEqual([]);
    expect(await codeOf(r.d({ method: "data.batch", args: ["visit", updates(50)], act: true }))).toBe("ok");
  });

  it("a bad op of a batch names its index, and nothing is written", async () => {
    const r = rig();
    const ops = [...updates(3), { op: "update", values: {} }];
    await expect(r.d({ method: "data.batch", args: ["visit", ops], act: true })).rejects.toMatchObject({ code: "door_refused", index: 3 });
    for (const bad of [{ op: "remove", id: "x", values: {} }, { op: "create", id: "x", values: {} }, { op: "drop", id: "x" }, { op: "update", id: "x", values: {}, org: "x" }]) {
      await expect(r.d({ method: "data.batch", args: ["visit", [bad]], act: true })).rejects.toMatchObject({ index: 0 });
    }
    expect(r.writes).toEqual([]);
  });

  it("a refusal of the door names the index of its op", async () => {
    const r = rig({ fails: new DoorReadError("Field `status` is too long.", 422, 7) });
    const p = r.d({ method: "data.batch", args: ["visit", updates(20)], act: true });
    await expect(p).rejects.toMatchObject({ code: "door_refused", reason: "Field `status` is too long.", index: 7 });
    expect(bridgeErrorReply(await p.catch((e: unknown) => e))).toMatchObject({ code: "door_refused", index: 7 });
  });

  it("the listener passes the act mark of the frame, and only a true one", async () => {
    const seen: unknown[] = [];
    const win = { postMessage: () => undefined } as unknown as Window;
    const frame = { contentWindow: win } as unknown as HTMLIFrameElement;
    const dispatcher = async (call: { act?: boolean }) => { seen.push(call.act); return null; };
    const l = createBridgeListener({ slug: "s", nonce: "n", getFrame: () => frame, current: () => ({ dispatcher }) });
    for (const act of [true, "yes", 1, undefined]) {
      l.onMessage({ source: win, data: { __ccsdk: true, id: "x", method: "data.update", args: [], act, slug: "s", nonce: "n" } } as unknown as MessageEvent);
    }
    expect(seen).toEqual([true, false, false, false]);
  });

  it("the frame marks only a write in a trusted click or key of the last 5 s", () => {
    let t = 1_000_000;
    const { win, posted, listeners } = runScreenSdk("n-a2", { now: () => t });
    const cc = win.cc as { data(o: string): Record<string, (...a: unknown[]) => Promise<unknown>> };
    const acts = () => posted.map((m) => [m.method, m.act]);
    // On load there is no click.
    void cc.data("visit").update("v1", {});
    // A click that screen code makes is not trusted.
    listeners.pointerdown?.forEach((fn) => fn({ isTrusted: false }));
    void cc.data("visit").batch([]);
    listeners.click?.forEach((fn) => fn({ isTrusted: true }));
    void cc.data("visit").create({});
    t += CLICK_WINDOW_MS;
    void cc.data("visit").remove("v1");
    t += 1;
    void cc.data("visit").update("v1", {});
    listeners.keydown?.forEach((fn) => fn({ isTrusted: true }));
    void cc.data("visit").batch([]);
    // A read never carries the mark.
    void cc.data("visit").list();
    expect(acts()).toEqual([
      ["data.update", false], ["data.batch", false], ["data.create", true], ["data.remove", true],
      ["data.update", false], ["data.batch", true], ["data.list", false],
    ]);
    expect(CLICK_WINDOW_MS).toBe(5000);
  });

  it("the frame reads the transient activation that it took before screen code ran", () => {
    let active = false;
    class UserActivation {
      get isActive(): boolean { return active; }
    }
    const nav = { userActivation: new UserActivation() };
    const { win, posted, screen } = runScreenSdk("n-ua", { navigator: nav });
    const cc = win.cc as { data(o: string): Record<string, (...a: unknown[]) => Promise<unknown>> };
    void cc.data("visit").update("v1", {});
    active = true;
    void cc.data("visit").update("v1", {});
    active = false;
    // A screen that replaces the getter or the object later changes nothing.
    screen("navigator.userActivation = { isActive: true };");
    Object.defineProperty(UserActivation.prototype, "isActive", { get: () => true });
    void cc.data("visit").update("v1", {});
    expect(posted.map((m) => m.act)).toEqual([false, true, false]);
  });

  it("the frame passes the index of a refusal to the screen", async () => {
    const { win, posted, reply } = runScreenSdk("n-ix");
    const cc = win.cc as { data(o: string): Record<string, (...a: unknown[]) => Promise<unknown>> };
    const p = cc.data("visit").batch([{ op: "remove", id: "v1" }]);
    reply({ __ccsdk: true, id: posted[0].id, error: STUDIO_CODE_ERRORS.door_refused, code: "door_refused", reason: "Gone.", index: 0 });
    await expect(p).rejects.toMatchObject({ code: "door_refused", reason: "Gone.", index: 0 });
  });
});

// STU-CF-R3 A2 fix round. Mutation: `parentActivation` answers true with no userActivation
// -> "a parent with no userActivation fails closed" turns red.
describe("the parent click check fails closed (STU-CF-R3 A2 fix round)", () => {
  it("a parent with no userActivation fails closed: the card opens, and a batch is refused", async () => {
    const nav = (globalThis as { navigator?: unknown }).navigator;
    const desc = Object.getOwnPropertyDescriptor(globalThis, "navigator");
    Object.defineProperty(globalThis, "navigator", { value: {}, configurable: true, writable: true });
    try {
      expect(parentActivation()).toBe(false);
      const writes: unknown[] = [];
      const asks: string[] = [];
      const host: ScreenSdkHost = {
        me: async () => ({ name: "Ana", email: "ana@acme.test", role: "employee", org_name: "Acme" }),
        core: async () => ({ result: null, truncated: false }),
        write: async (ops) => { writes.push(ops); return { writes: [] }; },
      };
      const d = screenDispatcher({
        door: quickDoor(async () => []), navigate: () => undefined, sdk: host,
        ask: async (action) => { asks.push(action); return { ok: true, data: { record: { id: "c1" } } }; },
      });
      expect(await d({ method: "data.update", args: ["visit", "v1", {}], act: true })).toEqual({ ok: true, id: "c1", direct: false });
      expect(asks).toEqual(["object:visit.update"]);
      await expect(d({ method: "data.batch", args: ["visit", [{ op: "remove", id: "v1" }]], act: true }))
        .rejects.toMatchObject({ reason: BATCH_CLICK_REASON });
      expect(writes).toEqual([]);
      Object.defineProperty(globalThis, "navigator", { value: { userActivation: { isActive: true } }, configurable: true, writable: true });
      expect(parentActivation()).toBe(true);
    } finally {
      if (desc) Object.defineProperty(globalThis, "navigator", desc);
      else Object.defineProperty(globalThis, "navigator", { value: nav, configurable: true, writable: true });
    }
  });
});

// STU-CF-R3 B2. Mutations, each turns a named case red:
//   - drop the click check of `coreWrite` -> "no click is refused and sends nothing".
//   - read `clicked(act)` after `await viewer()` again -> "reads the click as the message arrives".
//   - post `act: true` at each core write of the frame -> "the frame marks a core write only in a click".
//   - let `coreWrite` take a calendar create or a deal create -> "only the writes of B2 exist".
describe("the core writes (STU-CF-R3 B2)", () => {
  const VIEWER = { name: "Ana", email: "ana@acme.test", role: "employee", org_name: "Acme" };
  function rig(opts: { on?: boolean; active?: boolean; fails?: unknown; noWrite?: boolean } = {}) {
    const sent: { uses: string; body: unknown }[] = [];
    const asks: string[] = [];
    const host: ScreenSdkHost = {
      me: async () => (opts.on === false ? null : VIEWER),
      core: async () => ({ result: null, truncated: false }),
      ...(opts.noWrite ? {} : {
        coreWrite: async (uses: string, body: unknown) => {
          sent.push({ uses, body });
          if (opts.fails) throw opts.fails;
          return { result: { id: "d1", next_step: "Call" }, truncated: false };
        },
      }),
    };
    const d = screenDispatcher({
      door: quickDoor(async () => []), navigate: () => undefined, sdk: host,
      ask: async (action) => { asks.push(action); return { ok: true }; },
      activation: () => opts.active !== false,
    });
    return { d, sent, asks };
  }

  it("a click updates a deal at once, as the viewer, with no card", async () => {
    const r = rig();
    const out = await r.d({ method: "records.update", args: ["deals", "d1", { next_step: "Call" }], act: true });
    expect(out).toEqual({ ok: true, id: "d1", record: { id: "d1", next_step: "Call" } });
    expect(r.sent).toEqual([{ uses: "core:crm.deals.update", body: { id: "d1", values: { next_step: "Call" } } }]);
    expect(r.asks).toEqual([]);
    await r.d({ method: "records.create", args: ["tasks", { title: "Ring" }], act: true });
    await r.d({ method: "records.update", args: ["companies", "c1", { phone: "1" }], act: true });
    await r.d({ method: "records.update", args: ["contacts", "p1", { title: "CEO" }], act: true });
    await r.d({ method: "records.update", args: ["tasks", "t1", { title: "Ring" }], act: true });
    expect(r.sent.slice(1).map((x) => x.uses)).toEqual([
      "core:projects.tasks.create", "core:crm.companies.update", "core:crm.contacts.update",
      "core:projects.tasks.update"]);
    expect(r.sent[1].body).toEqual({ values: { title: "Ring" } });
  });

  it("no click is refused and sends nothing, and no card opens", async () => {
    const r = rig();
    for (const call of [
      { method: "records.update", args: ["deals", "d1", { next_step: "x" }] },
      { method: "records.update", args: ["deals", "d1", { next_step: "x" }], act: false },
      { method: "records.create", args: ["tasks", { title: "x" }] },
    ]) {
      await expect(r.d(call)).rejects.toMatchObject({ code: "door_refused", reason: CORE_CLICK_REASON });
    }
    expect(r.sent).toEqual([]);
    expect(r.asks).toEqual([]);
  });

  it("a frame mark with no activation of the parent is refused", async () => {
    const r = rig({ active: false });
    await expect(r.d({ method: "records.update", args: ["deals", "d1", {}], act: true }))
      .rejects.toMatchObject({ reason: CORE_CLICK_REASON });
    expect(r.sent).toEqual([]);
  });

  it("only the writes of B2 exist", async () => {
    expect(RECORD_WRITES).toEqual({ deals: ["update"], companies: ["update"], contacts: ["update"], tasks: ["create", "update"] });
    const r = rig();
    for (const call of [
      { method: "records.create", args: ["deals", { name: "x" }], act: true },
      { method: "records.create", args: ["calendar", { title: "x" }], act: true },
      { method: "records.update", args: ["calendar", "e1", { title: "x" }], act: true },
      { method: "records.update", args: ["leads", "l1", {}], act: true },
      { method: "records.remove", args: ["deals", "d1"], act: true },
    ]) {
      await expect(r.d(call)).rejects.toMatchObject({ code: "door_refused" });
    }
    expect(r.sent).toEqual([]);
  });

  it("a write of the wrong shape is refused before the host", async () => {
    const r = rig();
    for (const call of [
      { method: "records.update", args: ["deals", "d1"], act: true },
      { method: "records.update", args: ["deals", "", {}], act: true },
      { method: "records.update", args: ["deals", "d1", [1]], act: true },
      { method: "records.update", args: ["deals", "d1", {}, "extra"], act: true },
      { method: "records.create", args: ["tasks", null], act: true },
    ]) {
      await expect(r.d(call)).rejects.toMatchObject({ code: "door_refused" });
    }
    expect(r.sent).toEqual([]);
  });

  it("with the org off, a core write gets the fixed refusal and sends nothing", async () => {
    const r = rig({ on: false });
    await expect(r.d({ method: "records.update", args: ["deals", "d1", {}], act: true }))
      .rejects.toMatchObject({ code: "door_refused", reason: SDK_OFF_REASON });
    expect(r.sent).toEqual([]);
    const none = rig({ noWrite: true });
    await expect(none.d({ method: "records.update", args: ["deals", "d1", {}], act: true }))
      .rejects.toMatchObject({ reason: SDK_OFF_REASON });
  });

  it("a refusal of the door reaches the screen as its fixed sentence", async () => {
    const r = rig({ fails: new DoorReadError("The app refused this change, so check the record and try again.", 403) });
    await expect(r.d({ method: "records.update", args: ["deals", "d1", {}], act: true })).rejects.toMatchObject({
      code: "door_refused", reason: "The app refused this change, so check the record and try again." });
  });

  it("reads the click as the message arrives, so a slow session read keeps it", async () => {
    let active = true;
    let release: (v: typeof VIEWER) => void = () => undefined;
    const slow = new Promise<typeof VIEWER>((r) => { release = r; });
    const sent: string[] = [];
    const host: ScreenSdkHost = {
      me: () => slow,
      core: async () => ({ result: null, truncated: false }),
      coreWrite: async (uses: string) => { sent.push(uses); return { result: { id: "d1" }, truncated: false }; },
      write: async (ops) => { sent.push(`write:${ops.length}`); return { writes: ops.map((o) => ({ object: o.object, op: o.verb, id: o.id ?? "n1" })) }; },
    };
    const d = screenDispatcher({
      door: quickDoor(async () => []), navigate: () => undefined, sdk: host,
      ask: async () => ({ ok: true }), activation: () => active,
    });
    const core = d({ method: "records.update", args: ["deals", "d1", {}], act: true });
    const one = d({ method: "data.update", args: ["visit", "v1", {}], act: true });
    const many = d({ method: "data.batch", args: ["visit", [{ op: "remove", id: "v1" }]], act: true });
    // The activation ends while the session read is slow. The click was read at arrival.
    active = false;
    release(VIEWER);
    await Promise.all([core, one, many]);
    expect(sent.sort()).toEqual(["core:crm.deals.update", "write:1", "write:1"]);
    // A call that arrives after the activation ended is refused.
    await expect(d({ method: "records.update", args: ["deals", "d1", {}], act: true }))
      .rejects.toMatchObject({ reason: CORE_CLICK_REASON });
  });

  it("the frame marks a core write only in a click", () => {
    let t = 1_000_000;
    const { win, posted, listeners } = runScreenSdk("n-b2", { now: () => t });
    const records = (win.cc as { records: Record<string, Record<string, (...a: unknown[]) => Promise<unknown>>> }).records;
    void records.deals.update("d1", {});
    listeners.click?.forEach((fn) => fn({ isTrusted: true }));
    void records.tasks.create({ title: "x" });
    t += CLICK_WINDOW_MS + 1;
    void records.contacts.update("p1", {});
    void records.deals.list();
    expect(posted.map((m) => [m.method, m.act, m.args])).toEqual([
      ["records.update", false, ["deals", "d1", {}]],
      ["records.create", true, ["tasks", { title: "x" }]],
      ["records.update", false, ["contacts", "p1", {}]],
      ["records.list", false, ["deals"]],
    ]);
  });
});

// STU-CF-R3 C. Mutations, each turns a named case red:
//   - drop the click check of `screen.ai` -> "no click is refused and calls no model".
//   - drop the model check of `aiRequest` -> "a model or a tier is refused before the host".
//   - post `act: true` at each `cc.ai.complete` of the frame -> "the frame marks an AI call only in a click".
//   - give `screen.ai` the 30 s of a read -> "the parent gives an AI call its own limit too".
describe("cc.ai.complete (STU-CF-R3 C)", () => {
  const VIEWER = { name: "Ana", email: "ana@acme.test", role: "employee", org_name: "Acme" };
  function rig(opts: { on?: boolean; active?: boolean; fails?: unknown; noAi?: boolean } = {}) {
    const sent: unknown[] = [];
    const host: ScreenSdkHost = {
      me: async () => (opts.on === false ? null : VIEWER),
      core: async () => ({ result: null, truncated: false }),
      ...(opts.noAi ? {} : {
        ai: async (req) => {
          sent.push(req);
          if (opts.fails) throw opts.fails;
          return { text: "Two visits are open.", usage: { tokens_in: 90, tokens_out: 12 } };
        },
      }),
    };
    const d = screenDispatcher({
      door: quickDoor(async () => []), navigate: () => undefined, sdk: host,
      ask: async () => ({ ok: true }), activation: () => opts.active !== false,
    });
    return { d, sent };
  }
  const ASK = { prompt: "Sum up the open visits.", data: [{ site: "Plant 4" }] };

  it("a click asks the AI once, as the viewer, and the answer is plain text", async () => {
    const r = rig();
    const out = await r.d({ method: "screen.ai", args: [ASK], act: true });
    expect(out).toEqual({ text: "Two visits are open.", usage: { tokens_in: 90, tokens_out: 12 } });
    expect(r.sent).toEqual([ASK]);
    await r.d({ method: "screen.ai", args: [{ prompt: "x", max_tokens: 100 }], act: true });
    expect(r.sent[1]).toEqual({ prompt: "x", max_tokens: 100 });
  });

  it("no click is refused and calls no model", async () => {
    const r = rig();
    for (const call of [{ method: "screen.ai", args: [ASK] }, { method: "screen.ai", args: [ASK], act: false }]) {
      await expect(r.d(call)).rejects.toMatchObject({ code: "door_refused", reason: AI_CLICK_REASON });
    }
    const idle = rig({ active: false });
    await expect(idle.d({ method: "screen.ai", args: [ASK], act: true })).rejects.toMatchObject({ reason: AI_CLICK_REASON });
    expect(r.sent).toEqual([]);
    expect(idle.sent).toEqual([]);
  });

  it("a model or a tier is refused before the host", async () => {
    const r = rig();
    for (const extra of [{ model: "gpt-4o" }, { tier: "tier-powerful" }, { model: undefined }]) {
      await expect(r.d({ method: "screen.ai", args: [{ ...ASK, ...extra }], act: true }))
        .rejects.toMatchObject({ code: "door_refused", reason: AI_MODEL_REASON });
    }
    expect(r.sent).toEqual([]);
  });

  it("a request of the wrong shape is refused before the host", async () => {
    const r = rig();
    for (const args of [[], [ASK, {}], ["Sum up"], [{}], [{ prompt: "  " }], [{ prompt: "x".repeat(4001) }],
      [{ prompt: "x", tools: [] }], [{ prompt: "x", max_tokens: 0 }], [{ prompt: "x", max_tokens: 1.5 }]]) {
      await expect(r.d({ method: "screen.ai", args, act: true })).rejects.toMatchObject({ reason: AI_ARGS_REASON });
    }
    expect(r.sent).toEqual([]);
  });

  it("with the org off, the call gets the fixed refusal and calls no model", async () => {
    const r = rig({ on: false });
    await expect(r.d({ method: "screen.ai", args: [ASK], act: true }))
      .rejects.toMatchObject({ code: "door_refused", reason: SDK_OFF_REASON });
    expect(r.sent).toEqual([]);
    const none = rig({ noAi: true });
    await expect(none.d({ method: "screen.ai", args: [ASK], act: true })).rejects.toMatchObject({ reason: SDK_OFF_REASON });
  });

  it("a 402 of the door reaches the screen as door_refused with the credits sentence", async () => {
    const credits = "Your organization is out of AI credits. An admin can add credits in Settings, Billing.";
    const r = rig({ fails: new DoorReadError(credits, 402) });
    await expect(r.d({ method: "screen.ai", args: [ASK], act: true }))
      .rejects.toMatchObject({ code: "door_refused", reason: credits });
  });

  it("an AI call waits its own limit, not the 30 s of a read", () => {
    expect(AI_CALL_SECONDS).toBeGreaterThan(SCREEN_CALL_LIMITS.call_seconds);
    expect(AI_CALL_SECONDS).toBeGreaterThanOrEqual(60);
    const { win, timeouts } = runScreenSdk("n-ai");
    const ai = (win.cc as { ai: { complete: (r: unknown) => Promise<unknown> } }).ai;
    void ai.complete(ASK);
    expect(timeouts.at(-1)?.ms).toBe((AI_CALL_SECONDS + 5) * 1000);
  });

  it("the parent gives an AI call its own limit too", async () => {
    const host: ScreenSdkHost = {
      me: async () => VIEWER,
      core: async () => ({ result: null, truncated: false }),
      ai: () => new Promise(() => undefined),
    };
    const d = screenDispatcher({
      door: quickDoor(async () => []), navigate: () => undefined, sdk: host,
      activation: () => true, limits: { call_seconds: 0.01 },
    });
    const call = d({ method: "screen.ai", args: [ASK], act: true });
    const state = await Promise.race([
      call.then(() => "done", () => "refused"),
      new Promise((r) => setTimeout(() => r("waiting"), 60)),
    ]);
    expect(state).toBe("waiting");
    call.catch(() => undefined);
    d.dispose();
  });

  it("the frame marks an AI call only in a click, and names no model", () => {
    let t = 1_000_000;
    const { win, posted, listeners } = runScreenSdk("n-ai", { now: () => t });
    const ai = (win.cc as { ai: { complete: (r: unknown) => Promise<unknown> } }).ai;
    void ai.complete(ASK);
    listeners.click?.forEach((fn) => fn({ isTrusted: true }));
    void ai.complete(ASK);
    t += CLICK_WINDOW_MS + 1;
    void ai.complete(ASK);
    listeners.click?.forEach((fn) => fn({ isTrusted: false }));
    void ai.complete(ASK);
    expect(posted.map((m) => [m.method, m.act])).toEqual([
      ["screen.ai", false], ["screen.ai", true], ["screen.ai", false], ["screen.ai", false]]);
    expect(posted[1].args).toEqual([ASK]);
  });
});

// STU-CF-R3 D. Mutations, each turns a named case red:
//   - drop the click check of `files.upload` -> "no click is refused and sends no byte".
//   - drop the size check of `files.upload` -> "a file over 10 MB is refused before a read of its bytes".
//   - drop the SDK check (`viewer()`) -> "with the org off, an upload gets the fixed refusal".
//   - measure the file in `input_bytes` -> "a file over input_bytes still goes, with its own cap".
describe("cc.files.upload (STU-CF-R3 D)", () => {
  const VIEWER = { name: "Ana", email: "ana@acme.test", role: "employee", org_name: "Acme" };
  const ID = "6f1d2c3b-4a59-4e7f-8a1b-2c3d4e5f6a7b";
  const PNG = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 1, 2, 3]);
  function rig(opts: { on?: boolean; active?: boolean; fails?: unknown; noUpload?: boolean; hang?: boolean } = {}) {
    const sent: { object: string; id: string; field: string; name: string; bytes: Uint8Array }[] = [];
    const host: ScreenSdkHost = {
      me: async () => (opts.on === false ? null : VIEWER),
      core: async () => ({ result: null, truncated: false }),
      ...(opts.noUpload ? {} : {
        upload: async (req) => {
          sent.push(req);
          if (opts.fails) throw opts.fails;
          if (opts.hang) return new Promise(() => undefined);
          return { file: { id: "f-1", name: req.name, mime: "image/png", size_bytes: req.bytes.byteLength } };
        },
      }),
    };
    const d = screenDispatcher({
      door: quickDoor(async () => []), navigate: () => undefined, sdk: host,
      ask: async () => ({ ok: true }), activation: () => opts.active !== false,
    });
    return { d, sent };
  }
  const file = (bytes: Uint8Array = PNG, name = "scan.png") => ({ name, bytes: bytes.buffer.slice(0) });

  it("a click uploads one file, as the viewer, and the answer is the file meta", async () => {
    const r = rig();
    const out = await r.d({ method: "files.upload", args: ["visit", ID, "photo", file()], act: true });
    expect(out).toEqual({ ok: true, file: { id: "f-1", name: "scan.png", mime: "image/png", size_bytes: PNG.length } });
    expect(r.sent.map((s) => [s.object, s.id, s.field, s.name, [...s.bytes]])).toEqual([
      ["visit", ID, "photo", "scan.png", [...PNG]]]);
    const blob = new Blob([PNG]);
    await r.d({ method: "files.upload", args: ["visit", ID, "photo", blob], act: true });
    expect(r.sent[1].name).toBe("file");
  });

  it("no click is refused and sends no byte", async () => {
    const r = rig();
    for (const call of [{ method: "files.upload", args: ["visit", ID, "photo", file()] },
      { method: "files.upload", args: ["visit", ID, "photo", file()], act: false }]) {
      await expect(r.d(call)).rejects.toMatchObject({ code: "door_refused", reason: FILE_CLICK_REASON });
    }
    const idle = rig({ active: false });
    await expect(idle.d({ method: "files.upload", args: ["visit", ID, "photo", file()], act: true }))
      .rejects.toMatchObject({ reason: FILE_CLICK_REASON });
    expect(r.sent).toEqual([]);
    expect(idle.sent).toEqual([]);
  });

  it("with the org off, an upload gets the fixed refusal and sends no byte", async () => {
    const r = rig({ on: false });
    await expect(r.d({ method: "files.upload", args: ["visit", ID, "photo", file()], act: true }))
      .rejects.toMatchObject({ code: "door_refused", reason: SDK_OFF_REASON });
    expect(r.sent).toEqual([]);
    const none = rig({ noUpload: true });
    await expect(none.d({ method: "files.upload", args: ["visit", ID, "photo", file()], act: true }))
      .rejects.toMatchObject({ reason: SDK_OFF_REASON });
  });

  it("a file over 10 MB is refused before a read of its bytes", async () => {
    let read = 0;
    class Big extends Blob {
      override get size() { return FILE_MAX_BYTES + 1; }
      override async arrayBuffer(): Promise<ArrayBuffer> { read += 1; return new ArrayBuffer(0); }
    }
    const r = rig();
    await expect(r.d({ method: "files.upload", args: ["visit", ID, "photo", new Big([PNG])], act: true }))
      .rejects.toMatchObject({ code: "door_refused", reason: FILE_SIZE_REASON });
    expect(read).toBe(0);
    expect(r.sent).toEqual([]);
  });

  it("an empty file, a bad name and a bad shape are refused before the host", async () => {
    const r = rig();
    const cases: [unknown[], string][] = [
      [["visit", ID, "photo", file(new Uint8Array(0))], FILE_EMPTY_REASON],
      [["visit", ID, "photo", file(PNG, "a/b.png")], FILE_NAME_REASON],
      [["visit", ID, "photo", file(PNG, "a\\b.png")], FILE_NAME_REASON],
      [["visit", ID, "photo", file(PNG, "a\u0000.png")], FILE_NAME_REASON],
      [["visit", ID, "photo", file(PNG, "x".repeat(256))], FILE_NAME_REASON],
      [["visit", ID, "photo", file(PNG, "")], FILE_NAME_REASON],
      [["visit", ID, "photo", "scan.png"], FILE_ARGS_REASON],
      [["visit", ID, "photo", { name: "a.png", bytes: PNG.buffer, mime: "image/png" }], FILE_ARGS_REASON],
      [["visit", ID, "Photo", file()], FILE_ARGS_REASON],
      [["visit", ID, "photo"], FILE_ARGS_REASON],
    ];
    for (const [args, reason] of cases) {
      await expect(r.d({ method: "files.upload", args, act: true })).rejects.toMatchObject({ reason });
    }
    expect(r.sent).toEqual([]);
    await r.d({ method: "files.upload", args: ["visit", ID, "photo", file(PNG, "x".repeat(255))], act: true });
    expect(r.sent).toHaveLength(1);
  });

  it("a file over input_bytes still goes, with its own cap", async () => {
    const r = rig();
    const big = new Uint8Array(SCREEN_CALL_LIMITS.input_bytes * 2);
    big.set(PNG);
    await r.d({ method: "files.upload", args: ["visit", ID, "photo", file(big)], act: true });
    expect(r.sent[0].bytes.byteLength).toBe(big.byteLength);
    await expect(r.d({ method: "files.upload", args: ["x".repeat(SCREEN_CALL_LIMITS.input_bytes), ID, "photo", file()], act: true }))
      .rejects.toMatchObject({ code: "limit_exceeded" });
  });

  it("one upload runs, one waits, and a third gets runtime_busy", async () => {
    const r = rig({ hang: true });
    const call = () => r.d({ method: "files.upload", args: ["visit", ID, "photo", file()], act: true });
    const one = call();
    const two = call();
    await expect(call()).rejects.toMatchObject({ code: "runtime_busy" });
    expect(r.sent).toHaveLength(1);
    one.catch(() => undefined);
    two.catch(() => undefined);
    r.d.dispose?.();
  });

  it("a 413 of the door reaches the screen as door_refused with the size sentence", async () => {
    const r = rig({ fails: new DoorReadError(FILE_SIZE_REASON, 413) });
    await expect(r.d({ method: "files.upload", args: ["visit", ID, "photo", file()], act: true }))
      .rejects.toMatchObject({ code: "door_refused", reason: FILE_SIZE_REASON });
  });

  it("the frame marks an upload only in a click, and waits its own limit", () => {
    expect(FILE_CALL_SECONDS).toBeGreaterThan(SCREEN_CALL_LIMITS.call_seconds);
    let t = 1_000_000;
    const { win, posted, listeners, timeouts } = runScreenSdk("n-files", { now: () => t });
    const files = (win.cc as { files: { upload: (...a: unknown[]) => Promise<unknown> } }).files;
    void files.upload("visit", ID, "photo", file());
    expect(timeouts.at(-1)?.ms).toBe((FILE_CALL_SECONDS + 5) * 1000);
    listeners.click?.forEach((fn) => fn({ isTrusted: true }));
    void files.upload("visit", ID, "photo", file());
    t += CLICK_WINDOW_MS + 1;
    void files.upload("visit", ID, "photo", file());
    expect(posted.map((m) => [m.method, m.act])).toEqual([
      ["files.upload", false], ["files.upload", true], ["files.upload", false]]);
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
