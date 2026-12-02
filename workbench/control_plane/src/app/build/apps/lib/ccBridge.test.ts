import vm from "node:vm";

import { describe, expect, it } from "vitest";

import { STUDIO_CODE_ERRORS } from "@/lib/studio/codeErrors";
import type { Row, StudioDataDoor, StudioSource } from "@/lib/studio/dataDoor";
import { DoorReadError } from "@/lib/studio/realDoor";

import {
  APP_METHOD_NAMES,
  BridgeCallError,
  SCREEN_CALL_LIMITS,
  acceptsBridgeMessage,
  bridgeErrorReply,
  buildAppSrcDoc,
  buildScreenSdk,
  extractCcIconNames,
  newBridgeNonce,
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
//   - add `storage` to window.cc of SCREEN_SDK -> "has door and nav only".
//   - drop `true` (the capture phase) or the preventDefault of the click
//     listener -> "stops a click on a link, and asks the parent".
//   - drop the input check -> "refuses arguments over 1 MiB".
//   - drop the output check -> "refuses an answer over 4 MiB".
//   - drop `take()` -> "refuses the 21st call in one second".
//   - raise reads_at_once -> "runs at most 2 reads at once".
//   - drop the isInAppPath check -> "opens only an in-app href".

/** Run the screen SDK in a fake frame, and keep what it posts to its parent. */
function runScreenSdk(nonce = "n-screen") {
  const posted: Record<string, unknown>[] = [];
  const listeners: Record<string, ((ev: unknown) => void)[]> = {};
  const docListeners: { type: string; fn: (ev: unknown) => void; capture: boolean }[] = [];
  const parent = { postMessage: (m: Record<string, unknown>) => posted.push(m) };
  const win: Record<string, unknown> = {
    addEventListener: (t: string, fn: (ev: unknown) => void) => { (listeners[t] ??= []).push(fn); },
  };
  const box: Record<string, unknown> = {
    window: win,
    parent,
    document: {
      addEventListener: (type: string, fn: (ev: unknown) => void, capture: boolean) => docListeners.push({ type, fn, capture }),
    },
    console: { error: () => undefined },
    setTimeout,
    clearTimeout,
    Date,
    Promise,
    Object,
    Error,
    String,
  };
  const sdk = buildScreenSdk({ slug: "fixture", nonce });
  const code = sdk.replace(/^\s*<script>/, "").replace(/<\/script>\s*$/, "");
  vm.runInNewContext(code, box);
  const reply = (data: Record<string, unknown>) => listeners.message?.forEach((fn) => fn({ source: parent, data }));
  return { posted, win, docListeners, reply, sdk };
}

describe("the screen SDK (L1a D4, D5)", () => {
  it("has door and nav only, and no App Runtime method", () => {
    const { win, sdk } = runScreenSdk();
    const cc = win.cc as Record<string, Record<string, unknown>>;
    expect(Object.keys(cc).sort()).toEqual(["door", "nav"]);
    expect(Object.keys(cc.door)).toEqual(["read"]);
    expect(Object.keys(cc.nav)).toEqual(["open"]);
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
    const { posted, docListeners } = runScreenSdk();
    const click = docListeners.find((l) => l.type === "click");
    expect(click?.capture).toBe(true);
    let stopped = false;
    const anchor = { getAttribute: (n: string) => (n === "href" ? "/crm?tab=deals" : null) };
    click?.fn({ target: { closest: (sel: string) => (sel === "a[href]" ? anchor : null) }, preventDefault: () => { stopped = true; } });
    expect(stopped).toBe(true);
    expect(posted.at(-1)).toMatchObject({ method: "nav.open", args: ["/crm?tab=deals"], nonce: "n-screen" });
    // A click on no link changes nothing.
    stopped = false;
    click?.fn({ target: { closest: () => null }, preventDefault: () => { stopped = true; } });
    expect(stopped).toBe(false);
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
    const codes = await Promise.all(Array.from({ length: 21 }, () => codeOf(d(READ))));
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
