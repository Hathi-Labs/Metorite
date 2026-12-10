"use client";

/**
 * ccBridge — the Custom Apps capability bridge (Phase 2a: user / storage / ai
 * / tools).
 *
 * Two halves that speak one tiny RPC protocol over postMessage:
 *
 *  1. buildAppSrcDoc()  — injects a dependency-free `window.cc` SDK script into
 *     an app bundle before it is handed to <SandboxedHtml>. Inside the frame,
 *     every cc.* method posts `{ __ccsdk: true, id, method, args }` to the
 *     parent and awaits the matching `{ __ccsdk: true, id, result | error }`
 *     reply (30 s timeout). This holds even for `cc.tools.call()`, whose
 *     handshake with the backend can take two round-trips (see below) — the
 *     frame still only ever sends one request and awaits one reply.
 *  2. useCcBridge()     — the parent-side listener that validates each request,
 *     executes it against the App Runtime API (/api/apps/{slug}/…) with the
 *     VIEWER's session, and posts the reply back to the frame.
 *
 * The `__ccsdk` namespace flag is deliberately distinct from SandboxedHtml's
 * internal `__cc` flag (ccAction/ccSubmit/height) so the two protocols coexist
 * on the same window without ever colliding: each handler ignores the other's
 * messages.
 *
 * Besides the RPC calls, the SDK also mirrors frame errors (window.onerror,
 * unhandledrejection, console.error) to the parent as fire-and-forget
 * `{ __ccsdk, event: "console", … }` notifications — no `id`, so the RPC
 * broker ignores them; `useCcBridge({ onConsoleEvent })` surfaces them to
 * the Workshop's console drawer.
 *
 * `cc.tools.call(tool, args)` is the one RPC that can't be a simple
 * fetch-and-reply, because a human decision happens in between: dispatch()
 * POSTs `/api/apps/{slug}/tools/{tool}`; a 409 `confirmation_required` means
 * nothing ran yet, so it awaits `useCcBridge({ onToolConfirm })` for the
 * viewer's approve/deny before re-POSTing with `confirm:true`. All of that
 * multi-step handling happens on the PARENT side — invisible to the frame,
 * which just sees its one `call()` promise eventually resolve or reject.
 *
 * Trust model: the frame holds no token, no cookie, no credential — every call
 * is brokered by this page and executed as the viewing user (see RFC §4.4).
 *
 * L1a (task 4785, `ai_studio_rows/L1.md` D4) adds a second SDK on the SAME
 * envelope and the SAME broker: the screen SDK of a custom screen. It has only
 * `cc.door.read(source)` and the console events, never
 * storage, ai, tools or `user.me`. `useCcBridge` takes a dispatcher, and
 * {@link screenDispatcher} builds one from the screen methods table, with the
 * limits of §19.10 and the codes of `codeErrors.ts`. A page of the App Workshop
 * passes no dispatcher and keeps the App Runtime methods.
 *
 * Phase 2b adds `window.__ccTest` to the same injected script — a SEPARATE
 * global from `window.cc`, reusing the identical `__ccsdk` envelope with a
 * `test.` method prefix. It's a remote-control channel for `testRunner.ts`
 * (an outside, self-contained caller — NOT `useCcBridge`) to drive an app's
 * own DOM from a hidden offscreen iframe; see RFC §4.9. Apps never call it.
 */

import { useEffect, useRef } from "react";

import { isInAppPath } from "@/lib/inAppLink";
import { STUDIO_CODE_ERRORS, type StudioCodeError } from "@/lib/studio/codeErrors";
import {
  type CoreWriteBody, type Row, type ScreenAiRequest, type ScreenSdkHost, type ScreenViewer, type ScreenWriteOp, type StudioDataDoor, type StudioSource,
  rowsMeta,
} from "@/lib/studio/dataDoor";
import { BEAT_EVERY_MS } from "@/lib/studio/frameWatch";
import { STUDIO_LIMITS } from "@/lib/studio/limits";
import { FILE_TOO_LARGE_SENTENCE, SCREEN_FILE_MAX_BYTES, SCREEN_FILE_NAME_MAX } from "@/lib/studio/screenUpload";

// ─── In-frame SDK ─────────────────────────────────────────────────────────

/** Escape a value for safe embedding inside a <script> string literal. */
function safeScriptJson(value: unknown): string {
  return JSON.stringify(value ?? null)
    .replace(/</g, "\\u003c")
    .replace(/>/g, "\\u003e")
    .replace(/\u2028/g, "\\u2028")
    .replace(/\u2029/g, "\\u2029");
}

/**
 * The `window.cc` SDK injected into every app frame (preview AND published,
 * so behaviour is identical in both — no "works in preview, breaks live").
 * Dependency-free, promise-based, ~80 lines. `__SLUG__` / `__MODE__` /
 * `__NONCE__` are replaced with JSON literals at build time.
 *
 * NONCE (task 2433): every message to the parent carries the nonce that the
 * page wrote into THIS document. The parent's broker answers only its own
 * app frame AND only that nonce, so a chat artifact frame on the same page,
 * or a page this frame navigated itself to, gets no answer. The listener
 * below also takes a reply or a test request only from the parent window.
 */
const CC_SDK = `
<script>
  (function () {
    var SLUG = __SLUG__;
    var MODE = __MODE__;
    var NONCE = __NONCE__;
    var TIMEOUT_MS = 30000;
    var seq = 0;
    var pending = {};
    // Every cc.* method funnels here: post the request to the parent page and
    // await the matching reply by id. The parent brokers the actual API call.
    function call(method, args) {
      return new Promise(function (resolve, reject) {
        var id = "cc-" + MODE + "-" + (++seq) + "-" + Date.now();
        var timer = setTimeout(function () {
          delete pending[id];
          reject(new Error("cc." + method + " timed out after 30s"));
        }, TIMEOUT_MS);
        pending[id] = { resolve: resolve, reject: reject, timer: timer };
        try {
          parent.postMessage(
            {
              __ccsdk: true, id: id, method: method, args: args || [],
              slug: SLUG, mode: MODE, nonce: NONCE
            },
            "*"
          );
        } catch (e) {
          clearTimeout(timer);
          delete pending[id];
          reject(e);
        }
      });
    }
    window.addEventListener("message", function (ev) {
      // Only the page that holds this frame replies or drives a test. A
      // sibling frame can reach this window through parent.frames.
      if (ev.source !== parent) return;
      var d = ev.data;
      if (!d || typeof d !== "object" || d.__ccsdk !== true || !d.id) return;
      // A "test." method is an incoming REQUEST from an outside test runner
      // (see __ccTest below), not a reply to one of our own pending cc.*
      // calls — branch it off before the pending-lookup below, which only
      // ever matches replies keyed by ids *we* generated.
      if (typeof d.method === "string" && d.method.slice(0, 5) === "test.") {
        handleTestRequest(d);
        return;
      }
      var p = pending[d.id];
      if (!p) return;
      delete pending[d.id];
      clearTimeout(p.timer);
      if (d.error != null) p.reject(new Error(String(d.error)));
      else p.resolve(d.result);
    });
    // ── Console capture ──────────────────────────────────────────────
    // window.onerror / unhandledrejection / console.error are mirrored to
    // the parent as fire-and-forget notifications (event field, NO id — the
    // parent's RPC broker ignores them; its console listener picks them up).
    var CONSOLE_CAP = 2000;
    var lastConsoleKey = null;
    function postConsole(level, message, stack) {
      try {
        var msg = String(message == null ? "" : message).slice(0, CONSOLE_CAP);
        var stk = stack == null ? null : String(stack).slice(0, CONSOLE_CAP);
        // Dedupe identical consecutive messages (error loops spam otherwise).
        var key = level + "\\u0000" + msg + "\\u0000" + (stk || "");
        if (key === lastConsoleKey) return;
        lastConsoleKey = key;
        var payload = {
          __ccsdk: true,
          event: "console",
          level: level,
          message: msg,
          slug: SLUG,
          mode: MODE,
          nonce: NONCE
        };
        if (stk) payload.stack = stk;
        parent.postMessage(payload, "*");
      } catch (e) {
        /* fire-and-forget */
      }
    }
    var prevOnError = window.onerror;
    window.onerror = function (message, source, lineno, colno, error) {
      postConsole("error", message, error && error.stack);
      if (typeof prevOnError === "function") {
        return prevOnError.apply(this, arguments);
      }
      return false;
    };
    window.addEventListener("unhandledrejection", function (ev) {
      var r = ev && ev.reason;
      if (r instanceof Error) {
        postConsole("error", "Unhandled rejection: " + r.message, r.stack);
      } else {
        var text;
        try { text = typeof r === "string" ? r : JSON.stringify(r); }
        catch (e) { text = String(r); }
        postConsole("error", "Unhandled rejection: " + text, null);
      }
    });
    var origConsoleError = console.error;
    console.error = function () {
      try { origConsoleError.apply(console, arguments); } catch (e) {}
      var parts = [];
      var stack = null;
      for (var i = 0; i < arguments.length; i++) {
        var a = arguments[i];
        if (a instanceof Error) {
          parts.push(a.message);
          if (!stack && a.stack) stack = a.stack;
        } else if (typeof a === "object" && a !== null) {
          try { parts.push(JSON.stringify(a)); }
          catch (e) { parts.push(String(a)); }
        } else {
          parts.push(String(a));
        }
      }
      postConsole("error", parts.join(" "), stack);
    };
    function table(name) {
      return {
        list: function (opts) { return call("storage.list", [name, opts || {}]); },
        get: function (key) { return call("storage.get", [name, key]); },
        set: function (key, value, opts) { return call("storage.set", [name, key, value, opts || {}]); },
        "delete": function (key) { return call("storage.delete", [name, key]); }
      };
    }
    window.cc = {
      user: function () { return call("user.me", []); },
      storage: { table: table, kv: table("kv") },
      ai: {
        complete: function (prompt, opts) { return call("ai.complete", [prompt, opts || {}]); }
      },
      tools: {
        // One request, one eventual reply, same as every other cc.* method —
        // the confirm handshake (409 -> human decision -> re-POST) all happens
        // on the PARENT side (useCcBridge's dispatch()); the frame just awaits
        // the final outcome. A truthy "queued" on the resolved value means
        // "sent to the Approvals inbox, not executed yet" - not a normal
        // result - apps should branch on it rather than treat it as done.
        call: function (tool, args) { return call("tools.call", [tool, args || {}]); }
      }
    };
    // ── __ccTest: remote-control channel for the test runner (Phase 2b) ──
    // A SEPARATE global from window.cc — apps must never call this
    // themselves, it is testing infrastructure, not app capability. It
    // grants ZERO new power: the app's own script already has full
    // run-of-the-DOM under sandbox="allow-scripts" (no allow-same-origin
    // needed for that). The only thing missing, and the only thing this
    // adds, is a way for code OUTSIDE the frame (testRunner.ts, driving a
    // hidden offscreen iframe) to reach in — the opaque origin means it
    // cannot touch this window's properties directly, so the "reach in"
    // still has to happen over the same postMessage RPC as cc.* (see the
    // "test." branch in the message listener above); window.__ccTest below
    // is what that branch calls into.
    function requireEl(selector) {
      var el = document.querySelector(selector);
      if (!el) throw new Error("element not found: " + selector);
      return el;
    }
    window.__ccTest = {
      click: function (selector) {
        requireEl(selector).click();
        return true;
      },
      type: function (selector, text) {
        var el = requireEl(selector);
        el.value = text;
        el.dispatchEvent(new Event("input", { bubbles: true }));
        return true;
      },
      select: function (selector, value) {
        var el = requireEl(selector);
        el.value = value;
        el.dispatchEvent(new Event("change", { bubbles: true }));
        return true;
      },
      text: function (selector) {
        var el = document.querySelector(selector);
        return el ? (el.textContent == null ? "" : el.textContent) : null;
      },
      exists: function (selector) {
        return !!document.querySelector(selector);
      }
    };
    // Runs a test.* request against window.__ccTest and replies with the
    // same {__ccsdk,id,result|error} shape as every other RPC reply — the
    // test runner's own listener (its hidden-iframe counterpart to this
    // file's parent-side broker) awaits it exactly like useCcBridge's
    // caller awaits a cc.* reply.
    function handleTestRequest(d) {
      try {
        var fn = window.__ccTest[d.method.slice(5)];
        if (typeof fn !== "function") {
          throw new Error("unsupported in test mode: " + d.method);
        }
        var result = fn.apply(null, d.args || []);
        parent.postMessage({ __ccsdk: true, id: d.id, result: result }, "*");
      } catch (e) {
        parent.postMessage(
          { __ccsdk: true, id: d.id, error: e && e.message ? e.message : String(e) },
          "*"
        );
      }
    }
  })();
</script>`;

export interface BuildAppSrcDocOpts {
  slug: string;
  mode: "draft" | "live";
  /**
   * The page's bridge nonce ({@link newBridgeNonce}). The same value goes to
   * {@link useCcBridge}, which answers only messages that carry it.
   */
  nonce: string;
}

/**
 * A fresh, unguessable bridge nonce: 128 random bits as hex. A page makes ONE
 * for its app frame, writes it into the frame with {@link buildAppSrcDoc} and
 * hands it to {@link useCcBridge}. Never put it in a URL or a log line.
 */
export function newBridgeNonce(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

/**
 * Prepend the `window.cc` SDK to an app bundle so it is defined before any
 * app code runs. Injected right after <head> when present, else prepended.
 * The result is fed to <SandboxedHtml> (which supplies the sandbox + CSP).
 */
export function buildAppSrcDoc(
  bundleHtml: string,
  opts: BuildAppSrcDocOpts
): string {
  // Function replacers: a `$` in a value must stay a `$` (String.replace
  // reads `$&` and `$'` in a replacement STRING as patterns).
  const sdk = CC_SDK.replace("__SLUG__", () => safeScriptJson(opts.slug))
    .replace("__MODE__", () => safeScriptJson(opts.mode))
    .replace("__NONCE__", () => safeScriptJson(opts.nonce));
  // (\s[^>]*)? — match <head> / <head lang…> but never <header>.
  const headMatch = /<head(\s[^>]*)?>/i.exec(bundleHtml);
  if (headMatch) {
    const at = headMatch.index + headMatch[0].length;
    return bundleHtml.slice(0, at) + sdk + bundleHtml.slice(at);
  }
  return sdk + bundleHtml;
}

// ─── Screen SDK (L1a) ─────────────────────────────────────────────────────

/**
 * The `window.cc` SDK of a custom screen (L1a D4 and D5). The same envelope as
 * {@link CC_SDK}: each call posts `{ __ccsdk, id, method, args, slug, mode,
 * nonce }`, and takes a reply only from its parent. It has two methods and the
 * console events. A refusal rejects with an `Error` that carries `code` (one of
 * `STUDIO_CODE_ERRORS`) and, for `door_refused`, the `reason` of the door.
 *
 * The nonce (L1a fix round, P1-1). Screen code is member code, so it must never
 * read the nonce. A screen that had it could move the frame to a page of its
 * own, and that page could post reads with the nonce from the same window.
 *  - The script removes its own element first, before any screen code runs. So
 *    `document.documentElement.outerHTML` holds no nonce.
 *  - The nonce lives only in this closure. No property of `window`, of `cc` or
 *    of the DOM holds it.
 *  - The SDK takes the parent window and a bound `postMessage` at the start. A
 *    screen that later sets `window.parent`, or changes `Function.prototype`,
 *    never gets a message that carries the nonce.
 *  - On `pagehide` the SDK posts the event `left`. The broker then marks the
 *    frame dead at once, before the next document can load (`onFrameLeft`,
 *    {@link acceptsFrameLeft}). Without it, a page that holds its own `load`
 *    open would draw in the cell until its load ends.
 *  - The SDK posts the event `beat` at once and then every `BEAT_EVERY_MS` (L1b D6).
 *    A screen that calls `document.open()` erases the `pagehide` listener, but not
 *    this timer. When the frame moves on, the timer stops with its window, and the
 *    page kills a frame with no `beat` for `BEAT_LIMIT_MS` (`frameWatch.ts`). A
 *    screen that clears the timer only kills its own frame.
 *
 * The click listener runs in the capture phase. It reads the link through
 * `Element.prototype.closest` and `getAttribute`, taken at the start as `send` is.
 * It stops each click on an
 * `a[href]`, so a link never moves the frame. For a click of the viewer only
 * (`isTrusted`), it posts `nav.open` with the raw href on this nonce channel.
 * The `__cc` channel of the frame checks no nonce, so a link never goes that way.
 *
 * L1b D7 (owner answer 2026-12-04, links_only): `window.cc` has no `nav`, so screen
 * code has no callable that posts `nav.open`. A click that screen code makes
 * (`a.click()` or `dispatchEvent`) is not trusted, so the listener stops it and
 * posts nothing. Only a click of the viewer on a link moves the viewer.
 *
 * STU-L1c D2: `window.cc.door` holds `read` and `run`, and no other method.
 * `run(action, args)` posts `door.run` with those two values only. The parent adds
 * `ask=1` and draws a card (D4), so the frame cannot name a `request_id`, a view or
 * a query key. A `door.run` waits for at most `runSeconds` (300 s plus two calls), and
 * each other call for `call_seconds` (D5, audit H3, fix round P2).
 *
 * STU-CF-R3 A1 and B1: `window.cc` also holds `me()`, `data(object)` with `list` and `get`, and
 * `records` with `deals`, `companies`, `contacts` and `tasks` (`list` and `get`) and `calendar`
 * (`list` only). Each one posts its method and its plain args on the same nonce channel, and the
 * frame names no identity, no org, no action id and no offset. The parent answers each one as the
 * viewer, and with `STUDIO_SCREEN_SDK_ORGS` off it answers one fixed refusal ({@link SDK_OFF_REASON}).
 *
 * STU-CF-R3 A2: `data(object)` also holds `create`, `update`, `remove` and `batch`. Each one posts
 * `act: true` only when the viewer clicked or pressed a key in the frame in the last
 * {@link CLICK_WINDOW_MS}, or while the frame has a transient user activation. The SDK takes the
 * reader of `navigator.userActivation`, `Date.now` and its listeners before any screen code runs.
 * ⚠️ The frame is untrusted, so `act` is a claim. It only stops a screen that writes on load. The
 * parent checks its own activation too ({@link parentActivation}), and the gateway holds the walls.
 *
 * STU-CF-R3 B2: `records.deals`, `.companies` and `.contacts` also hold `update(id, values)`, and
 * `records.tasks` holds `create(values)` and `update(id, values)`. Each one posts `act` as a write of
 * `data` does. With no click the parent refuses it ({@link CORE_CLICK_REASON}), because no card exists
 * for a core write.
 *
 * STU-CF-R3 C: `window.cc.ai.complete({prompt, data, max_tokens})` posts `screen.ai` with `act`, as a
 * write does. The parent refuses it with no click ({@link AI_CLICK_REASON}), because each call spends
 * credits. The frame names no model and no tier. The answer is `{text, usage}`: plain text, never code.
 *
 * STU-CF-R3 D: `window.cc.files.upload(object, id, field, file)` posts `files.upload` with `act`, as a
 * write does. `file` is a `File`, a `Blob` or `{name, bytes}`, and the message carries it by structured
 * clone. The parent refuses it with no click ({@link FILE_CLICK_REASON}). The frame names no type: the
 * gateway reads the type from the bytes.
 */
const SCREEN_SDK = `
<script>
  (function () {
    var me = document.currentScript;
    if (me && me.parentNode) me.parentNode.removeChild(me);
    me = null;
    var P = window.parent;
    var send = Function.prototype.bind.call(P.postMessage, P);
    // The click listener reads the link through these two, taken now, so a screen
    // that replaces Element.prototype later cannot point a click at its own href.
    var closestOf = Function.prototype.bind.call(Function.prototype.call, Element.prototype.closest);
    var attrOf = Function.prototype.bind.call(Function.prototype.call, Element.prototype.getAttribute);
    var SLUG = __SLUG__;
    var MODE = "screen";
    var NONCE = __NONCE__;
    var TIMEOUT_MS = __TIMEOUT__;
    var APPROVAL_MS = __APPROVAL_TIMEOUT__;
    var ACT_MS = __ACT_MS__;
    var AI_MS = __AI_TIMEOUT__;
    var FILE_MS = __FILE_TIMEOUT__;
    var seq = 0;
    var pending = Object.create(null);
    // STU-CF-R3 A2. The click guard, taken before any screen code runs: the reader of the
    // transient activation, the clock, and the time of the last trusted click or key.
    var nowMs = Date.now;
    var lastGesture = -1;
    var uaActive = null;
    try {
      var ua = typeof navigator !== "undefined" ? navigator.userActivation : null;
      var uaGet = ua ? Object.getOwnPropertyDescriptor(Object.getPrototypeOf(ua), "isActive") : null;
      if (uaGet && typeof uaGet.get === "function") uaActive = Function.prototype.bind.call(Function.prototype.call, uaGet.get, ua);
    } catch (e) { uaActive = null; }
    function gesture(ev) { if (ev && ev.isTrusted === true) lastGesture = nowMs(); }
    window.addEventListener("pointerdown", gesture, true);
    window.addEventListener("click", gesture, true);
    window.addEventListener("keydown", gesture, true);
    function clicked() {
      try { if (uaActive && uaActive() === true) return true; } catch (e) {}
      return lastGesture >= 0 && nowMs() - lastGesture <= ACT_MS;
    }
    function fail(code, message, reason, index) {
      var e = new Error(String(message));
      e.code = code;
      if (reason) e.reason = String(reason);
      if (typeof index === "number") e.index = index;
      return e;
    }
    function call(method, args, ms, act) {
      return new Promise(function (resolve, reject) {
        var id = "cc-screen-" + (++seq) + "-" + Date.now();
        var timer = setTimeout(function () {
          delete pending[id];
          reject(fail("timeout", __TIMEOUT_TEXT__));
        }, ms || TIMEOUT_MS);
        pending[id] = { resolve: resolve, reject: reject, timer: timer };
        try {
          send({ __ccsdk: true, id: id, method: method, args: args || [], act: act === true, slug: SLUG, mode: MODE, nonce: NONCE }, "*");
        } catch (e) {
          clearTimeout(timer);
          delete pending[id];
          reject(e);
        }
      });
    }
    window.addEventListener("message", function (ev) {
      if (ev.source !== P) return;
      var d = ev.data;
      if (!d || typeof d !== "object" || d.__ccsdk !== true || !d.id) return;
      var p = pending[d.id];
      if (!p) return;
      delete pending[d.id];
      clearTimeout(p.timer);
      if (d.error != null) p.reject(fail(d.code || "door_refused", d.error, d.reason, d.index));
      else p.resolve(d.result);
    });
    window.addEventListener("pagehide", function () {
      try { send({ __ccsdk: true, event: "left", slug: SLUG, mode: MODE, nonce: NONCE }, "*"); } catch (e) {}
    });
    var every = setInterval;
    function beat() {
      try { send({ __ccsdk: true, event: "beat", slug: SLUG, mode: MODE, nonce: NONCE }, "*"); } catch (e) {}
    }
    beat();
    every(beat, __BEAT_MS__);
    var CONSOLE_CAP = 2000;
    var lastConsoleKey = null;
    function postConsole(level, message, stack) {
      try {
        var msg = String(message == null ? "" : message).slice(0, CONSOLE_CAP);
        var stk = stack == null ? null : String(stack).slice(0, CONSOLE_CAP);
        var key = level + "\\u0000" + msg + "\\u0000" + (stk || "");
        if (key === lastConsoleKey) return;
        lastConsoleKey = key;
        // One literal, never a later write: a setter that a screen puts on
        // Object.prototype must never see an object that holds the nonce.
        send(stk
          ? { __ccsdk: true, event: "console", level: level, message: msg, stack: stk, slug: SLUG, mode: MODE, nonce: NONCE }
          : { __ccsdk: true, event: "console", level: level, message: msg, slug: SLUG, mode: MODE, nonce: NONCE }, "*");
      } catch (e) {}
    }
    window.addEventListener("error", function (ev) {
      postConsole("error", ev && ev.message, ev && ev.error && ev.error.stack);
    });
    window.addEventListener("unhandledrejection", function (ev) {
      var r = ev && ev.reason;
      postConsole("error", "Unhandled rejection: " + (r && r.message ? r.message : String(r)), r && r.stack);
    });
    var origConsoleError = console.error;
    console.error = function () {
      try { origConsoleError.apply(console, arguments); } catch (e) {}
      var parts = [];
      for (var i = 0; i !== arguments.length; i++) {
        var a = arguments[i];
        parts.push(a instanceof Error ? a.message : String(a));
      }
      postConsole("error", parts.join(" "), null);
    };
    document.addEventListener("click", function (e) {
      var a = null;
      try { a = e.target ? closestOf(e.target, "a[href]") : null; } catch (err) { a = null; }
      if (!a) return;
      e.preventDefault();
      if (e.isTrusted !== true) return;
      var href = "";
      try { href = attrOf(a, "href") || ""; } catch (err) { return; }
      if (!href || href.charAt(0) === "#") return;
      call("nav.open", [href]).catch(function () {});
    }, true);
    function reader(kind, withGet, canUpdate, canCreate) {
      var r = { list: function (args) { return call("records.list", args === undefined ? [kind] : [kind, args]); } };
      if (withGet) r.get = function (id) { return call("records.get", [kind, id]); };
      if (canUpdate) r.update = function (id, values) { var a = clicked(); return call("records.update", [kind, id, values], TIMEOUT_MS, a); };
      if (canCreate) r.create = function (values) { var a = clicked(); return call("records.create", [kind, values], TIMEOUT_MS, a); };
      return Object.freeze(r);
    }
    window.cc = Object.freeze({
      door: Object.freeze({
        read: function (source) { return call("door.read", [source]); },
        run: function (action, args) { return call("door.run", args === undefined ? [action] : [action, args], APPROVAL_MS); }
      }),
      me: function () { return call("me", []); },
      data: function (object) {
        var name = String(object);
        return Object.freeze({
          list: function (query) { return call("data.list", query === undefined ? [name] : [name, query]); },
          get: function (id) { return call("data.get", [name, id]); },
          create: function (values) { var a = clicked(); return call("data.create", [name, values], APPROVAL_MS, a); },
          update: function (id, values) { var a = clicked(); return call("data.update", [name, id, values], APPROVAL_MS, a); },
          remove: function (id) { var a = clicked(); return call("data.remove", [name, id], APPROVAL_MS, a); },
          batch: function (ops) { var a = clicked(); return call("data.batch", [name, ops], TIMEOUT_MS, a); }
        });
      },
      ai: Object.freeze({
        complete: function (request) { var a = clicked(); return call("screen.ai", [request], AI_MS, a); }
      }),
      files: Object.freeze({
        upload: function (object, id, field, file) { var a = clicked(); return call("files.upload", [object, id, field, file], FILE_MS, a); }
      }),
      records: Object.freeze({
        deals: reader("deals", true, true, false),
        companies: reader("companies", true, true, false),
        contacts: reader("contacts", true, true, false),
        tasks: reader("tasks", true, true, true),
        calendar: reader("calendar", false, false, false)
      }),
      // STU-CF-R3: the runtime tells the page once what the first paint held. The page of the author check reads it.
      rendered: function (painted, note) { postConsole("render", (painted ? "painted" : "blank") + (note ? ": " + String(note) : ""), null); }
    });
  })();
</script>`;

export interface BuildScreenSdkOpts {
  /** The id of the screen. The broker answers only this id ({@link acceptsBridgeMessage}). */
  slug: string;
  /** The page's bridge nonce ({@link newBridgeNonce}), the same value as for {@link useCcBridge}. */
  nonce: string;
}

/**
 * The `<script>` of the screen SDK, for the body of a screen frame before the
 * runtime (`CustomScreen.tsx`). The values go in as JSON with each `<` escaped.
 */
export function buildScreenSdk(opts: BuildScreenSdkOpts): string {
  return SCREEN_SDK.replace("__SLUG__", () => safeScriptJson(opts.slug))
    .replace("__NONCE__", () => safeScriptJson(opts.nonce))
    .replace("__TIMEOUT__", () => String(SCREEN_CALL_LIMITS.call_seconds * 1000))
    .replace("__APPROVAL_TIMEOUT__", () => String(runSeconds(SCREEN_CALL_LIMITS) * 1000))
    .replace("__ACT_MS__", () => String(CLICK_WINDOW_MS))
    .replace("__AI_TIMEOUT__", () => String((AI_CALL_SECONDS + 5) * 1000))
    .replace("__FILE_TIMEOUT__", () => String((FILE_CALL_SECONDS + 5) * 1000))
    .replace("__BEAT_MS__", () => String(BEAT_EVERY_MS))
    .replace("__TIMEOUT_TEXT__", () => safeScriptJson(STUDIO_CODE_ERRORS.timeout));
}

// SandboxedHtml's `icons` prop pre-resolves Lucide icons into inline SVG
// (the sandboxed frame has no network access to fetch them itself) — but it
// needs to be TOLD which names an app's HTML actually references. This scans
// for both call shapes instructions.md documents for T1 apps: `ccIcon('Name')`
// and `<span data-cc-icon="Name">`. T2 apps import lucide-react directly and
// never need this — icons compile into the bundle like any other component.
const CC_ICON_CALL_RE = /ccIcon\(\s*["']([A-Za-z][A-Za-z0-9]*)["']\s*\)/g;
const CC_ICON_ATTR_RE = /data-cc-icon=["']([A-Za-z][A-Za-z0-9]*)["']/g;

/** Every distinct icon name an app's HTML asks for via `ccIcon(...)` or
 * `data-cc-icon="..."` — feed the result to `buildIconMap` (lib/iconSvg)
 * and pass it as `<SandboxedHtml icons={...}>`. */
export function extractCcIconNames(html: string): string[] {
  const names = new Set<string>();
  for (const m of html.matchAll(CC_ICON_CALL_RE)) names.add(m[1]);
  for (const m of html.matchAll(CC_ICON_ATTR_RE)) names.add(m[1]);
  return [...names];
}

// ─── Parent-side broker ───────────────────────────────────────────────────

/** What the broker of one page expects of a message from its app frame. */
export interface BridgeExpectation {
  slug: string;
  nonce: string;
  /** The app's own frame, or null before it mounts. */
  frame: HTMLIFrameElement | null;
}

/**
 * Whether the broker may act on this message (task 2433). All three hold:
 *   1. it comes from the app's OWN frame window — not a chat artifact frame,
 *      not another frame of the page;
 *   2. it names this app's slug. A message with no slug is refused;
 *   3. it carries the nonce that the page wrote into that frame's document.
 *
 * ⚠️ Check 1 does not hold after a navigation. When the frame moves itself to
 * another page, `contentWindow` stays the same window, so a message of the new
 * page passes check 1. Only the nonce stops it, and only while code in the frame
 * cannot read the nonce:
 *  - The screen SDK ({@link buildScreenSdk}) removes its script element before
 *    any screen code runs, and keeps the nonce in its closure. So a screen cannot
 *    pass the nonce to a page that it opens. `CustomScreen` also counts the
 *    `load` events of the frame, and marks the frame dead at the second one.
 *  - The App Runtime SDK ({@link CC_SDK}) keeps its script in the DOM. App code
 *    can read the nonce there and give it to a page that it opens. That gap is
 *    open (`ai_studio_rows/L1.md`, open items of the L1a fix round).
 */
export function acceptsBridgeMessage(
  ev: Pick<MessageEvent, "source" | "data">,
  expect: BridgeExpectation,
): boolean {
  const own = expect.frame?.contentWindow ?? null;
  if (!own || ev.source !== own) return false;
  const d = ev.data as Record<string, unknown> | null;
  if (!d || typeof d !== "object") return false;
  if (typeof d.slug !== "string" || d.slug !== expect.slug) return false;
  if (!expect.nonce || typeof d.nonce !== "string" || d.nonce !== expect.nonce) return false;
  return true;
}

/**
 * Whether a `left` event is for this frame (L1a fix round, P1-1). The screen SDK
 * posts it from `pagehide`, while its document already goes. Chromium then gives
 * the message a source that is no longer `frame.contentWindow` (measured in
 * `e2e/studio-custom-screen.spec.ts`), so check 1 of {@link acceptsBridgeMessage}
 * would refuse it. The slug and the nonce must match, and a frame must be mounted.
 * Only the SDK holds the nonce, and the worst that a `left` can do is stop the frame.
 */
export function acceptsFrameLeft(
  ev: Pick<MessageEvent, "data">,
  expect: BridgeExpectation,
): boolean {
  if (!expect.frame) return false;
  const d = ev.data as Record<string, unknown> | null;
  if (!d || typeof d !== "object" || d.__ccsdk !== true || d.event !== "left") return false;
  if (typeof d.slug !== "string" || d.slug !== expect.slug) return false;
  return !!expect.nonce && typeof d.nonce === "string" && d.nonce === expect.nonce;
}

/** The methods of the App Runtime SDK ({@link CC_SDK}). A screen gets none of them. */
export const APP_METHOD_NAMES: readonly string[] = Object.freeze([
  "user.me", "storage.list", "storage.get", "storage.set", "storage.delete", "ai.complete", "tools.call",
]);

/** One call of an SDK, as the broker hands it to a dispatcher. */
export interface BridgeCall {
  method: string;
  args: unknown[];
  /**
   * STU-CF-R3 A2. True when the frame says that the viewer clicked or pressed a key in it in the last
   * {@link CLICK_WINDOW_MS}. A claim of untrusted code: only a write reads it, and only to choose
   * between a direct write and the card.
   */
  act?: boolean;
}

/**
 * Runs one call for a frame, and resolves with the answer. A throw is the
 * refusal. `dispose`, when present, stops each queued call: {@link useCcBridge}
 * calls it when its listener goes.
 */
export type BridgeDispatcher = ((call: BridgeCall) => Promise<unknown>) & { dispose?: () => void };

/**
 * A refusal of a screen call, with one code of `STUDIO_CODE_ERRORS` (§19.10
 * rule 17). `message` is the sentence of the code. `reason` is the sentence of
 * the door, for `door_refused`.
 */
export class BridgeCallError extends Error {
  readonly code: StudioCodeError;
  readonly reason?: string;
  /** STU-CF-R3 A2. The index of the op of a batch that the door refused, when one did. */
  readonly index?: number;
  constructor(code: StudioCodeError, reason?: string, index?: number) {
    super(STUDIO_CODE_ERRORS[code]);
    this.name = "BridgeCallError";
    this.code = code;
    if (reason) this.reason = reason;
    if (typeof index === "number") this.index = index;
  }
}

/** The limits of the broker of one screen frame (§19.10, kind `browser`). */
export const SCREEN_CALL_LIMITS = Object.freeze({
  input_bytes: STUDIO_LIMITS.browser.input_bytes,
  output_bytes: STUDIO_LIMITS.browser.output_bytes,
  calls_per_second: STUDIO_LIMITS.browser.door_calls_per_second,
  call_seconds: 30,
  /**
   * STU-L1c D5. A `door.run` waits for the decision of the member for at most 300 s. Then the
   * screen gets `timeout`, and the cell declines the request (audit H1).
   */
  approval_seconds: 300,
  /** STU-L1c D5. A frame opens at most 5 requests for each mount. The sixth `door.run` gets `runtime_busy`. */
  asks_per_mount: 5,
  /** At most 2 reads at once for each frame. The gateway allows 3 for each org (`READERS_PER_ORG`). */
  reads_at_once: 2,
  /** At most 8 reads wait for a slot. The next one gets `runtime_busy` at once. */
  reads_waiting: 8,
});

/**
 * STU-L1c fix round P2. The limit of one `door.run` in the SDK and the dispatcher: the 300 s wait
 * for the member, plus the approve and the spend (one call each). The ask handler ends an ask that
 * is not committed at `approval_seconds`. So this limit never cuts a spend that runs after Approve.
 */
export function runSeconds(lim: { approval_seconds: number; call_seconds: number }): number {
  return lim.approval_seconds + 2 * lim.call_seconds;
}

/** The bytes of the JSON of `value`, in UTF-8. */
export function jsonBytes(value: unknown): number {
  const text = JSON.stringify(value === undefined ? null : value);
  return new TextEncoder().encode(text ?? "null").length;
}

/** A token bucket of `rate` calls a second, full at the start. */
export function tokenBucket(rate: number, now: () => number): () => boolean {
  let tokens = rate;
  let last = now();
  return () => {
    const t = now();
    tokens = Math.min(rate, tokens + ((t - last) * rate) / 1000);
    last = t;
    if (tokens < 1) return false;
    tokens -= 1;
    return true;
  };
}

/** The read queue of one frame: what runs, what waits. */
export interface ReadQueue {
  /**
   * Run `job` when a slot is free. With `cap` jobs already waiting, it rejects at
   * once with `runtime_busy`. When `gone` aborts while the job waits, the job
   * leaves the queue and never starts, and the promise rejects with the reason.
   */
  run<T>(job: () => Promise<T>, gone?: AbortSignal): Promise<T>;
  /** Drop each waiting job, and start no job again. A running job ends by itself. */
  dispose(): void;
  size(): { running: number; waiting: number };
}

/**
 * At most `n` jobs run at once, and at most `cap` wait, in order (L1a fix round,
 * P1-2). Without a cap and a drop, a screen that calls 20 times a second filled
 * the queue without end. Each job that timed out still ran later as a real read,
 * after the frame was gone, and the frame held the read slots of the organization.
 */
export function readQueue(n: number, cap: number): ReadQueue {
  let running = 0;
  let disposed = false;
  const waiting: { start: () => void; drop: (err: unknown) => void }[] = [];
  const next = () => {
    while (!disposed && running < n && waiting.length) {
      const w = waiting.shift() as (typeof waiting)[number];
      w.start();
    }
  };
  return {
    run<T>(job: () => Promise<T>, gone?: AbortSignal): Promise<T> {
      return new Promise<T>((resolve, reject) => {
        if (disposed) return reject(new BridgeCallError("runtime_busy"));
        if (gone?.aborted) return reject(gone.reason);
        const onGone = () => {
          const i = waiting.indexOf(entry);
          if (i >= 0) {
            waiting.splice(i, 1);
            reject(gone?.reason);
          }
        };
        const entry = {
          start: () => {
            gone?.removeEventListener("abort", onGone);
            running += 1;
            let p: Promise<T>;
            try {
              p = job();
            } catch (err) {
              p = Promise.reject(err);
            }
            p.then(resolve, reject).finally(() => {
              running -= 1;
              next();
            });
          },
          drop: (err: unknown) => {
            gone?.removeEventListener("abort", onGone);
            reject(err);
          },
        };
        if (running < n && !waiting.length) return entry.start();
        if (waiting.length >= cap) return reject(new BridgeCallError("runtime_busy"));
        gone?.addEventListener("abort", onGone, { once: true });
        waiting.push(entry);
      });
    },
    dispose() {
      disposed = true;
      for (const w of waiting.splice(0)) w.drop(new BridgeCallError("runtime_busy"));
    },
    size: () => ({ running, waiting: waiting.length }),
  };
}

/** A refusal of the door, as a screen call reads it (D4). */
export function doorRefusal(err: unknown): BridgeCallError {
  if (err instanceof BridgeCallError) return err;
  const e = err as { name?: unknown; status?: unknown; message?: unknown; index?: unknown } | null;
  if (e && e.name === "DoorReadError" && e.status === 503) return new BridgeCallError("runtime_busy");
  const reason = e && typeof e.message === "string" && e.message ? e.message : undefined;
  return new BridgeCallError("door_refused", reason, typeof e?.index === "number" ? e.index : undefined);
}

function readSource(raw: unknown): StudioSource {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) throw new BridgeCallError("door_refused", "A read names a source with an action.");
  const { action, args } = raw as { action?: unknown; args?: unknown };
  if (typeof action !== "string" || !action || action.length > 200) throw new BridgeCallError("door_refused", "A read names a source with an action.");
  if (args !== undefined && (args === null || typeof args !== "object" || Array.isArray(args))) {
    throw new BridgeCallError("door_refused", "The args of a read are an object.");
  }
  return args === undefined ? { action } : { action, args: args as Record<string, unknown> };
}

/** STU-L1c D2. The action and the args of one `door.run`. The frame names nothing else. */
function runArgs(raw: unknown[]): { action: string; args: Record<string, unknown> } {
  const [action, args] = raw;
  if (raw.length > 2 || typeof action !== "string" || !action || action.length > 200) {
    throw new BridgeCallError("door_refused", "A change names an action and its args.");
  }
  if (args !== undefined && (args === null || typeof args !== "object" || Array.isArray(args))) {
    throw new BridgeCallError("door_refused", "The args of a change are an object.");
  }
  return { action, args: (args ?? {}) as Record<string, unknown> };
}

/**
 * STU-L1c D4 to D6a. The ask handler of a screen cell. It asks the door for a card, waits for the
 * member, spends the request on Approve and resolves with the answer of the spend. It throws a
 * {@link BridgeCallError} for each refusal. When `gone` aborts (the 300 s end, or the frame went),
 * it removes the card, spends nothing, declines the request and rejects with `gone.reason`.
 */
export type ScreenAskHandler = (action: string, args: Record<string, unknown>, gone: AbortSignal) => Promise<unknown>;

/** STU-L1c D6a. The reason of a `door.run` in a host with no ask handler. */
export const NO_ASK_REASON = "This screen cannot ask for a change here.";

/** STU-CF-R3. The one refusal of `cc.me`, `cc.data` and `cc.records` while the screen SDK is off. */
export const SDK_OFF_REASON = "This screen cannot read that here yet.";
/**
 * STU-CF-R3 A2. The window of the click guard: a write of a screen is direct only when the viewer
 * clicked or pressed a key in the frame in the last 5 s. 5 s is the transient user activation of
 * Chromium, so the frame mark and the mark of the parent ({@link parentActivation}) agree.
 */
export const CLICK_WINDOW_MS = 5_000;
/** STU-CF-R3 A2. The most ops of one `cc.data(o).batch`: `MAX_WRITES_PER_BATCH` of `studio_rules.py`. */
export const BATCH_MAX = 50;
/** STU-CF-R3 A2. The fixed refusal of a batch of more than {@link BATCH_MAX} ops. Nothing runs. */
export const BATCH_CAP_REASON = "A batch holds at most 50 writes, so split it into batches of 50 or fewer.";
/** STU-CF-R3 A2. The refusal of a batch with no click. A batch has no card, so it never asks. */
export const BATCH_CLICK_REASON = "A batch runs only in a click of the viewer.";
/** STU-CF-R3 A2. The refusal of an op of a batch of the wrong shape. */
export const BATCH_OP_REASON = "Each write of a batch is {op: \"create\", values}, {op: \"update\", id, values} or {op: \"remove\", id}.";

/**
 * STU-CF-R3 A2. The activation of the PARENT page: true while the browser holds a transient user
 * activation. A click in a frame of the page activates the page too (HTML, activation notification).
 * It fails closed: with no `navigator.userActivation`, the parent has no signal and answers false.
 * That browser then gets the card for each write, and the door refuses a batch.
 */
export function parentActivation(): boolean {
  const nav = (globalThis as { navigator?: { userActivation?: { isActive?: unknown } } }).navigator;
  return nav?.userActivation?.isActive === true;
}

/** STU-CF-R3 A1. The refusal of a cursor that another list made. */
export const CURSOR_REASON = "That cursor belongs to another list. Start the list again with no cursor.";
/** STU-CF-R3 A1. The most rows of one page of `cc.data(o).list`, as `PAGE_MAX` of `acb_common/paging.py`. */
export const PAGE_MAX = 100;
/** STU-CF-R3 A1. The default page, as `DEFAULT_LIMIT` of `studio_query.py`. */
export const PAGE_DEFAULT = 25;
/** STU-CF-R3 A1. The last offset that a page may start at, as `MAX_OFFSET` of `studio_query.py`. */
export const MAX_OFFSET = 10_000;

/**
 * STU-CF-R3 B2. The writes of each kind of `cc.records`, as `app_manifests.SCREEN_WRITE_OPS` names
 * them. The calendar has none: a calendar create waits on the class decision of MCP-P4.
 */
export const RECORD_WRITES: Readonly<Record<string, readonly ("create" | "update")[]>> = Object.freeze({
  deals: ["update"],
  companies: ["update"],
  contacts: ["update"],
  tasks: ["create", "update"],
});
/**
 * STU-CF-R3 B2. The refusal of a core write with no click of the viewer. A core write has no card, so
 * it never asks, and nothing is sent.
 */
export const CORE_CLICK_REASON = "A change of company data runs only in a click of the viewer.";

/**
 * STU-CF-R3 C. The longest wait of `cc.ai.complete` in the parent, in seconds: the 60 s of the BFF and
 * a margin. The frame waits 5 s more, so the answer of the parent comes first.
 */
export const AI_CALL_SECONDS = 65;
/** STU-CF-R3 C. The most characters of the prompt of `cc.ai.complete`, as `screen_ai.MAX_PROMPT_CHARS`. */
export const AI_PROMPT_MAX = 4_000;
/** STU-CF-R3 C. The refusal of `cc.ai.complete` with no click. Each call spends credits, so nothing is sent. */
export const AI_CLICK_REASON = "A screen asks the AI only in a click of the viewer.";
/** STU-CF-R3 C. The refusal of a request that names a model or a tier, as `screen_ai.NO_MODEL_TEXT`. */
export const AI_MODEL_REASON = "A screen cannot choose the model. The app picks it.";
/** STU-CF-R3 C. The refusal of a request of the wrong shape. */
export const AI_ARGS_REASON =
  "cc.ai.complete takes one object: prompt, a text of 1 to 4000 characters, and data and max_tokens if you need them.";
const AI_KEYS = new Set(["prompt", "data", "max_tokens"]);

/** STU-CF-R3 C. The request of `cc.ai.complete`, checked. A key `model` or `tier` is refused first. */
export function aiRequest(args: unknown[]): ScreenAiRequest {
  const raw = args[0];
  if (args.length !== 1 || !isPlainObject(raw)) throw new BridgeCallError("door_refused", AI_ARGS_REASON);
  if (Object.hasOwn(raw, "model") || Object.hasOwn(raw, "tier")) throw new BridgeCallError("door_refused", AI_MODEL_REASON);
  if (Object.keys(raw).some((k) => !AI_KEYS.has(k))) throw new BridgeCallError("door_refused", AI_ARGS_REASON);
  const { prompt, data, max_tokens } = raw;
  if (typeof prompt !== "string" || !prompt.trim() || prompt.length > AI_PROMPT_MAX) {
    throw new BridgeCallError("door_refused", AI_ARGS_REASON);
  }
  if (max_tokens !== undefined && (typeof max_tokens !== "number" || !Number.isInteger(max_tokens) || max_tokens < 1)) {
    throw new BridgeCallError("door_refused", AI_ARGS_REASON);
  }
  return { prompt, ...(data !== undefined ? { data } : {}), ...(max_tokens !== undefined ? { max_tokens } : {}) };
}

/**
 * STU-CF-R3 D. The longest wait of `cc.files.upload` in the parent, in seconds: the 60 s of the BFF and
 * a margin. The frame waits 5 s more, so the answer of the parent comes first.
 */
export const FILE_CALL_SECONDS = 65;
/**
 * STU-CF-R3 D. The most bytes of one file of `cc.files.upload`: `files_store.MAX_FILE_BYTES` of the
 * gateway. It is more than `input_bytes` of {@link SCREEN_CALL_LIMITS}, so the file has its own cap.
 */
export const FILE_MAX_BYTES = SCREEN_FILE_MAX_BYTES;
/** STU-CF-R3 D. The refusal of `cc.files.upload` with no click. Nothing is sent. */
export const FILE_CLICK_REASON = "A screen uploads a file only in a click of the viewer.";
/** STU-CF-R3 D. The refusal of an upload of the wrong shape. */
export const FILE_ARGS_REASON =
  "cc.files.upload takes the object, the record id, the file field and one file: a File, a Blob or {name, bytes}.";
/** STU-CF-R3 D. The refusal of a bad name, as `screen_files.BAD_NAME_TEXT` of the gateway. */
export const FILE_NAME_REASON =
  "The name of a file holds 1 to 255 characters, with no slash and no control character.";
/** STU-CF-R3 D. The refusal of a file over {@link FILE_MAX_BYTES}, as the BFF and the gateway say it. */
export const FILE_SIZE_REASON = FILE_TOO_LARGE_SENTENCE;
/** STU-CF-R3 D. The refusal of an empty file, as `screen_files.EMPTY_TEXT` of the gateway. */
export const FILE_EMPTY_REASON = "The file is empty, so pick a file with content.";
/** The characters that a file name never holds: a slash, a backslash, a control or format character, a break. */
const FILE_NAME_BAD = /[/\\\p{Cc}\p{Cf}\p{Cs}\u2028\u2029]/u;

/**
 * STU-CF-R3 D. True for a name that the gateway keeps: 1 to 255 characters (code points), not blank,
 * not `.` or `..`, with no slash and no control character. The gateway checks it again.
 */
export function fileNameOk(name: unknown): name is string {
  if (typeof name !== "string") return false;
  const n = [...name].length;
  if (n < 1 || n > SCREEN_FILE_NAME_MAX || !name.trim() || name === "." || name === "..") return false;
  return !FILE_NAME_BAD.test(name);
}

/** STU-CF-R3 D. One file of `cc.files.upload`, before the read of its bytes. */
interface FileArg {
  name: string;
  size: number;
  read: () => Promise<Uint8Array<ArrayBuffer>>;
}

/**
 * STU-CF-R3 D. The file argument of `cc.files.upload`: a `File`, a `Blob` (its name is `file`) or
 * `{name, bytes}` with an `ArrayBuffer` or a typed array. Each other value is {@link FILE_ARGS_REASON}.
 * The size is read with no read of the bytes, so a file over the cap is refused before any copy.
 */
export function fileArg(raw: unknown): FileArg {
  if (typeof Blob !== "undefined" && raw instanceof Blob) {
    const named = (raw as Blob & { name?: unknown }).name;
    return {
      name: typeof named === "string" && named ? named : "file",
      size: raw.size,
      read: async () => new Uint8Array(await raw.arrayBuffer()),
    };
  }
  if (isPlainObject(raw) && Object.keys(raw).every((k) => k === "name" || k === "bytes") && typeof raw.name === "string") {
    const bytes = raw.bytes;
    if (bytes instanceof ArrayBuffer) {
      return { name: raw.name, size: bytes.byteLength, read: async () => new Uint8Array(bytes.slice(0)) };
    }
    if (ArrayBuffer.isView(bytes) && bytes.buffer instanceof ArrayBuffer) {
      const view = bytes;
      return {
        name: raw.name,
        size: view.byteLength,
        read: async () => new Uint8Array((view.buffer as ArrayBuffer).slice(view.byteOffset, view.byteOffset + view.byteLength)),
      };
    }
  }
  throw new BridgeCallError("door_refused", FILE_ARGS_REASON);
}

/** STU-CF-R3 B1. The app of each kind of `cc.records`, and the path key of its `get`. */
export const RECORD_KINDS: Readonly<Record<string, { app: string; idKey: string | null }>> = Object.freeze({
  deals: { app: "crm", idKey: "record_id" },
  companies: { app: "crm", idKey: "record_id" },
  contacts: { app: "crm", idKey: "record_id" },
  tasks: { app: "projects", idKey: "task_id" },
  // The calendar has a list only. A calendar create waits on the class decision of MCP-P4.
  calendar: { app: "projects", idKey: null },
});

const OBJECT_NAME = /^[a-z][a-z0-9_]{0,47}$/;
/** The methods that can open a card, so each one waits as long as a `door.run`. */
const CARD_METHODS = new Set(["door.run", "data.create", "data.update", "data.remove"]);
const LIST_KEYS = new Set(["where", "order", "limit", "cursor"]);

const isPlainObject = (v: unknown): v is Record<string, unknown> =>
  !!v && typeof v === "object" && !Array.isArray(v) && Object.getPrototypeOf(v) === Object.prototype;

/** JSON with sorted keys, so two equal values give one text. */
export function canonJson(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(canonJson).join(",")}]`;
  if (value && typeof value === "object") {
    const o = value as Record<string, unknown>;
    return `{${Object.keys(o).sort().map((k) => `${JSON.stringify(k)}:${canonJson(o[k])}`).join(",")}}`;
  }
  return JSON.stringify(value === undefined ? null : value);
}

/** FNV-1a of `text`, as 8 hex digits. A check, not a secret: an offset is no secret. */
function fnv(text: string): string {
  let h = 0x811c9dc5;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return h.toString(16).padStart(8, "0");
}

const b64url = (text: string): string => btoa(text).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const unb64url = (text: string): string => atob(text.replace(/-/g, "+").replace(/_/g, "/"));

/**
 * STU-CF-R3 A1. The opaque cursor of one list: base64url of `{o, h}`. `o` is the offset of the next
 * page. `h` is a hash of the key of the dispatcher, the object, the filter and the sort. So a cursor
 * works only for the same list of the same frame.
 */
export function makeCursor(key: string, object: string, where: unknown, order: unknown, offset: number): string {
  return b64url(JSON.stringify({ o: offset, h: fnv(`${key}\u0000${object}\u0000${canonJson({ where, order })}`) }));
}

/** STU-CF-R3 A1. The offset of `cursor`, or a `door_refused` when another list made it. */
export function readCursor(key: string, object: string, where: unknown, order: unknown, cursor: unknown): number {
  if (typeof cursor !== "string" || cursor.length > 200) throw new BridgeCallError("door_refused", CURSOR_REASON);
  let parsed: unknown;
  try {
    parsed = JSON.parse(unb64url(cursor));
  } catch {
    throw new BridgeCallError("door_refused", CURSOR_REASON);
  }
  const p = parsed as { o?: unknown; h?: unknown } | null;
  const offset = p?.o;
  if (typeof offset !== "number" || !Number.isInteger(offset) || offset < 0 || offset > MAX_OFFSET) {
    throw new BridgeCallError("door_refused", CURSOR_REASON);
  }
  const want = fnv(`${key}\u0000${object}\u0000${canonJson({ where, order })}`);
  if (p?.h !== want) throw new BridgeCallError("door_refused", CURSOR_REASON);
  return offset;
}

/** A random key for the cursors of one dispatcher. */
function cursorKey(): string {
  const bytes = new Uint8Array(8);
  globalThis.crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

/** STU-CF-R3 A1. One page of `cc.data(o).list`, as the frame reads it. */
export interface ScreenPage {
  rows: Row[];
  total: number | null;
  atLeast: number | null;
  next: string | null;
}

export interface ScreenDispatcherOptions {
  /** The door of the viewer: `createRealDoor` on a page of an app, `makeSampleDoor` in a preview. */
  door: StudioDataDoor;
  /**
   * STU-CF-R3 A1 and B1. The host of `cc.me`, `cc.data` and `cc.records`: the `sdk` of the real door.
   * With none, or with a host whose `me` answers null (the org is off), each of those gets
   * `door_refused` with {@link SDK_OFF_REASON}, and nothing is read.
   */
  sdk?: ScreenSdkHost;
  /**
   * STU-L1c D6a. The ask handler of the cell. With none, `door.run` gets `door_refused` and opens no
   * request. Only `CodeScreenCell` passes one.
   */
  ask?: ScreenAskHandler;
  /** Opens an in-app href in the parent, such as `router.push`. */
  navigate: (href: string) => void;
  /**
   * STU-CF-R3 A2. The activation of the parent page, read at each write. Default:
   * {@link parentActivation}. A direct write needs the click mark of the frame AND this.
   */
  activation?: () => boolean;
  /** For a test. Default: `Date.now`. */
  now?: () => number;
  /** For a test. Default: {@link SCREEN_CALL_LIMITS}. */
  limits?: Partial<Record<keyof typeof SCREEN_CALL_LIMITS, number>>;
}

/** The dispatcher of one screen frame. The frame owner disposes it when the frame goes. */
export type ScreenDispatcher = BridgeDispatcher & {
  /** Stop for good: drop each queued read, refuse each new call, and answer no running call. */
  dispose(): void;
  stats(): { running: number; waiting: number; disposed: boolean };
};

/**
 * The dispatcher of one screen frame (L1a D4). The methods table holds
 * `door.read`, `door.run` (STU-L1c D2) and `nav.open`, and the reads of STU-CF-R3:
 * `me`, `data.list`, `data.get`, `records.list` and `records.get`. Each of those reads
 * the viewer from `sdk` first, and gets {@link SDK_OFF_REASON} with no host or with the
 * org off. `me` reads no arg of the frame. A cursor of `data.list` is made here, and a
 * cursor of another list is refused. A `door.run` goes to
 * the ask handler of the cell, never to `door.run` of the door, so no `door.run` is direct.
 *
 * STU-CF-R3 A2: `data.create`, `data.update`, `data.remove` and `data.batch` write the app's own
 * objects. With the org on and a click ({@link CLICK_WINDOW_MS}, the `act` mark of the frame and
 * {@link parentActivation}), each one is ONE direct call of `sdk.write`, all or none, one at a time.
 * Without the click, a create, an update or a remove opens the card of the ask handler, as `door.run`
 * does, and counts in `asks_per_mount`. A batch has no card: with no click it gets
 * {@link BATCH_CLICK_REASON}. A batch of more than {@link BATCH_MAX} ops gets {@link BATCH_CAP_REASON}. One ask runs at a time, at most `asks_per_mount` run for the frame, and
 * each waits at most `runSeconds` (D5). The ask handler holds the 300 s wait itself. `dispose` aborts an open ask, and the
 * handler then declines its request (D6). Each call passes the limits of §19.10:
 * 20 calls a second, arguments at most 1 MiB, an answer at most 4 MiB, 30 s,
 * and at most 2 reads at once. At most 8 reads wait, and a read that times out
 * leaves the queue and never runs (P1-2).
 *
 * STU-CF-R3 C: `screen.ai` (`cc.ai.complete`) is ONE call of `sdk.ai`, one at a time, after a click only
 * ({@link AI_CLICK_REASON}). A request that names a model or a tier gets {@link AI_MODEL_REASON}.
 * It waits at most {@link AI_CALL_SECONDS}. Each refusal is a
 * {@link BridgeCallError}.
 *
 * STU-CF-R3 D: `files.upload` (`cc.files.upload`) is ONE call of `sdk.upload`, after a click only
 * ({@link FILE_CLICK_REASON}). One upload runs at a time, and one more waits: a third gets
 * `runtime_busy`. It waits at most {@link FILE_CALL_SECONDS}. ⚠️ The file BYPASSES `input_bytes` on
 * purpose: a file may hold {@link FILE_MAX_BYTES}, which is more than `input_bytes`. So the size check
 * of `run` measures only the first three args, and the file has its own cap of {@link FILE_MAX_BYTES},
 * read from its size before any copy of its bytes. The BFF and the gateway cap the size again.
 *
 * The rate check comes before the size check. So a stream of large posts costs
 * the parent a refusal, not a `JSON.stringify` each time.
 *
 * `dispose` stops it for good. The door has no abort signal (`createRealDoor`
 * passes none to `fetch`), so a read that already runs goes to its end. Its
 * answer is dropped, and no queued read starts after `dispose`.
 */
export function screenDispatcher(opts: ScreenDispatcherOptions): ScreenDispatcher {
  const lim = { ...SCREEN_CALL_LIMITS, ...(opts.limits ?? {}) };
  const now = opts.now ?? Date.now;
  const take = tokenBucket(lim.calls_per_second, now);
  const reads = readQueue(lim.reads_at_once, lim.reads_waiting);
  const live = new Set<AbortController>();
  let disposed = false;
  // STU-L1c D5. One open ask at a time, and at most `asks_per_mount` for this frame.
  let asking = false;
  let asks = 0;
  // STU-CF-R3 A1. The key of the cursors of this frame.
  const key = cursorKey();
  // STU-CF-R3 A2. One direct write of the frame at a time, and at most 8 wait.
  const writes = readQueue(1, lim.reads_waiting);
  // STU-CF-R3 C. One AI call of the frame at a time, and at most 8 wait.
  const aiCalls = readQueue(1, lim.reads_waiting);
  // STU-CF-R3 D. One upload of the frame at a time, and one more waits. A file can hold 10 MB.
  const uploads = readQueue(1, 1);
  const activeParent = opts.activation ?? parentActivation;
  /** The viewer of the session, or the fixed refusal while the screen SDK is off. */
  const viewer = async (): Promise<ScreenViewer> => {
    const host = opts.sdk;
    let found: ScreenViewer | null = null;
    try {
      found = host ? await host.me() : null;
    } catch (err) {
      throw doorRefusal(err);
    }
    if (!found) throw new BridgeCallError("door_refused", SDK_OFF_REASON);
    return found;
  };
  /** One read of the door in the read queue, with its refusal. */
  const queued = (source: StudioSource, gone: AbortSignal): Promise<Row[]> => reads.run(async () => {
    try {
      return await opts.door.read(source);
    } catch (err) {
      throw doorRefusal(err);
    }
  }, gone);
  const sized = <T,>(out: T, gone: AbortSignal): T => {
    if (gone.aborted) throw gone.reason;
    if (jsonBytes(out) > lim.output_bytes) throw new BridgeCallError("limit_exceeded");
    return out;
  };
  const objectName = (raw: unknown): string => {
    if (typeof raw !== "string" || !OBJECT_NAME.test(raw)) throw new BridgeCallError("door_refused", "Name an object of this app.");
    return raw;
  };
  const coreRead = async (kind: unknown, verb: "list" | "get", args: Record<string, unknown>, gone: AbortSignal) => {
    const k = typeof kind === "string" && Object.hasOwn(RECORD_KINDS, kind) ? RECORD_KINDS[kind] : undefined;
    if (!k || (verb === "get" && !k.idKey)) throw new BridgeCallError("door_refused", "A screen has no such read.");
    await viewer();
    const host = opts.sdk as ScreenSdkHost;
    const out = await reads.run(async () => {
      try {
        return await host.core(`core:${k.app}.${kind as string}.${verb}`, args);
      } catch (err) {
        throw doorRefusal(err);
      }
    }, gone);
    return sized({ result: out.result, truncated: out.truncated }, gone);
  };
  /**
   * STU-CF-R3 B2. One core write as the viewer, in the write queue. It needs the click mark of the
   * frame AND the activation of the parent. With no click it is refused, and nothing is sent: no card
   * exists for a core write. It answers `{ok, id, record}`: the record that the app gave back.
   */
  const coreWrite = async (kind: unknown, verb: "create" | "update", body: CoreWriteBody, act: boolean,
    gone: AbortSignal) => {
    const k = typeof kind === "string" && Object.hasOwn(RECORD_KINDS, kind) ? RECORD_KINDS[kind] : undefined;
    const verbs = typeof kind === "string" && Object.hasOwn(RECORD_WRITES, kind) ? RECORD_WRITES[kind] : [];
    if (!k || !verbs.includes(verb)) throw new BridgeCallError("door_refused", "A screen has no such change.");
    await viewer();
    // `act` is the click guard that `run` read as the message arrived.
    if (!act) throw new BridgeCallError("door_refused", CORE_CLICK_REASON);
    const host = opts.sdk as ScreenSdkHost;
    if (!host.coreWrite) throw new BridgeCallError("door_refused", SDK_OFF_REASON);
    const out = await writes.run(async () => {
      try {
        return await host.coreWrite!(`core:${k.app}.${kind as string}.${verb}`, body);
      } catch (err) {
        throw doorRefusal(err);
      }
    }, gone);
    const record = isPlainObject(out.result) ? out.result : null;
    const id = typeof record?.id === "string" ? record.id : body.id ?? null;
    return sized({ ok: true, id, record }, gone);
  };
  /** STU-L1c D5. One `door.run` card: one open at a time, and at most `asks_per_mount` a mount. */
  const card = async (action: string, body: Record<string, unknown>, gone: AbortSignal): Promise<unknown> => {
    const ask = opts.ask;
    if (!ask) throw new BridgeCallError("door_refused", NO_ASK_REASON);
    if (asking || asks >= lim.asks_per_mount) throw new BridgeCallError("runtime_busy");
    asking = true;
    asks += 1;
    try {
      const out = await ask(action, body, gone);
      if (gone.aborted) throw gone.reason;
      if (jsonBytes(out) > lim.output_bytes) throw new BridgeCallError("limit_exceeded");
      return out;
    } finally {
      asking = false;
    }
  };
  /** STU-CF-R3 A2. The click guard: the mark of the frame AND the activation of the parent. */
  const clicked = (act: boolean): boolean => act && activeParent() === true;
  const recordId = (raw: unknown): string => {
    if (typeof raw !== "string" || !raw || raw.length > 64) throw new BridgeCallError("door_refused", "A write names the id of one record.");
    return raw;
  };
  /** STU-CF-R3 A2. One op of `cc.data(o).batch`, as the host takes it. */
  const batchOp = (object: string, raw: unknown, i: number): ScreenWriteOp => {
    const bad = () => new BridgeCallError("door_refused", BATCH_OP_REASON, i);
    if (!isPlainObject(raw)) throw bad();
    const { op, id, values } = raw;
    if (Object.keys(raw).some((k) => k !== "op" && k !== "id" && k !== "values")) throw bad();
    if (op === "create" && id === undefined && isPlainObject(values)) return { object, verb: "create", data: values };
    if (op === "update" && typeof id === "string" && id && id.length <= 64 && isPlainObject(values)) {
      return { object, verb: "update", id, data: values };
    }
    if (op === "remove" && typeof id === "string" && id && id.length <= 64 && values === undefined) return { object, verb: "delete", id };
    throw bad();
  };
  /** STU-CF-R3 A2. ONE direct call of the host for *ops*, in the write queue. */
  const direct = (ops: ScreenWriteOp[], gone: AbortSignal) => writes.run(async () => {
    const host = opts.sdk;
    if (!host?.write) throw new BridgeCallError("door_refused", SDK_OFF_REASON);
    try {
      return await host.write(ops);
    } catch (err) {
      throw doorRefusal(err);
    }
  }, gone);
  /**
   * STU-CF-R3 A2. One create, update or remove: direct after a click, else the card of `door.run`.
   * Both answer `{ok, id, direct}`. `id` is the id of the record, or null when the card gave none.
   */
  const oneWrite = async (op: ScreenWriteOp, act: boolean, gone: AbortSignal) => {
    await viewer();
    if (act) {
      const out = await direct([op], gone);
      return sized({ ok: true, id: out.writes[0]?.id ?? null, direct: true }, gone);
    }
    const body: Record<string, unknown> = op.verb === "create" ? { data: op.data }
      : op.verb === "update" ? { id: op.id, data: op.data } : { id: op.id };
    const out = await card(`object:${op.object}.${op.verb}`, body, gone) as { ok?: unknown; data?: unknown } | null;
    const data = (out && typeof out === "object" && isPlainObject(out.data) ? out.data : {}) as Record<string, unknown>;
    const rec = isPlainObject(data.record) ? data.record : null;
    const id = typeof rec?.id === "string" ? rec.id : typeof data.id === "string" ? data.id : op.id ?? null;
    return sized({ ok: out?.ok !== false, id, direct: false }, gone);
  };
  const methods: Readonly<Record<string, (args: unknown[], gone: AbortSignal, act: boolean) => Promise<unknown>>> = {
    // STU-CF-R3 A1. The frame names nothing: the answer is the session viewer, and no arg is read.
    "me": async (_args, gone) => {
      const v = await viewer();
      return sized({ name: v.name, email: v.email, role: v.role, org_name: v.org_name }, gone);
    },
    // STU-CF-R3 A1. One page of an object of the app, with its total and an opaque cursor.
    "data.list": async (args, gone) => {
      const object = objectName(args[0]);
      const raw = args[1] === undefined ? {} : args[1];
      if (!isPlainObject(raw) || Object.keys(raw).some((k) => !LIST_KEYS.has(k)) || args.length > 2) {
        throw new BridgeCallError("door_refused", "A list takes where, order, limit and cursor only.");
      }
      const { where, order, limit, cursor } = raw;
      if (limit !== undefined && (typeof limit !== "number" || !Number.isInteger(limit) || limit < 1)) {
        throw new BridgeCallError("door_refused", "The limit of a list is a whole number of 1 or more.");
      }
      await viewer();
      const size = Math.min(limit === undefined ? PAGE_DEFAULT : (limit as number), PAGE_MAX);
      const offset = cursor === undefined || cursor === null ? 0 : readCursor(key, object, where, order, cursor);
      const body: Record<string, unknown> = { limit: size, offset };
      if (where !== undefined) body.filter = where;
      if (order !== undefined) body.sort = order;
      const rows = await queued({ action: `object:${object}.list`, args: body }, gone);
      const meta = rowsMeta(rows);
      const total = typeof meta?.total === "number" ? meta.total : null;
      const atLeast = typeof meta?.atLeast === "number" ? meta.atLeast : null;
      const end = offset + rows.length;
      const more = total !== null ? end < total : rows.length >= size;
      const next = more && rows.length > 0 && end <= MAX_OFFSET ? makeCursor(key, object, where, order, end) : null;
      return sized({ rows: rows.map((r) => ({ ...r })), total, atLeast, next } satisfies ScreenPage, gone);
    },
    // STU-CF-R3 A1. One record of an object of the app, or null.
    "data.get": async (args, gone) => {
      const object = objectName(args[0]);
      const id = args[1];
      if (typeof id !== "string" || !id || id.length > 64 || args.length > 2) {
        throw new BridgeCallError("door_refused", "A get names the id of one record.");
      }
      await viewer();
      const rows = await queued({ action: `object:${object}.get`, args: { id } }, gone);
      return sized(rows[0] ? { ...rows[0] } : null, gone);
    },
    // STU-CF-R3 B1. A list of a core app as the viewer. The args are the query of the app's route.
    "records.list": async (args, gone) => {
      const raw = args[1] === undefined ? {} : args[1];
      if (!isPlainObject(raw) || args.length > 2) throw new BridgeCallError("door_refused", "The args of a read are an object.");
      return coreRead(args[0], "list", raw, gone);
    },
    // STU-CF-R3 B1. One record of a core app as the viewer, by its id.
    "records.get": async (args, gone) => {
      const id = args[1];
      if (typeof id !== "string" || !id || id.length > 64 || args.length > 2) {
        throw new BridgeCallError("door_refused", "A get names the id of one record.");
      }
      const k = typeof args[0] === "string" && Object.hasOwn(RECORD_KINDS, args[0]) ? RECORD_KINDS[args[0]] : undefined;
      return coreRead(args[0], "get", k?.idKey ? { [k.idKey]: id } : {}, gone);
    },
    // STU-CF-R3 B2. A change of a core record as the viewer, in a click only.
    "records.update": async (args, gone, act) => {
      const id = recordId(args[1]);
      const values = args[2];
      if (!isPlainObject(values) || args.length > 3) throw new BridgeCallError("door_refused", "An update sends the id and the values that change.");
      return coreWrite(args[0], "update", { id, values }, act, gone);
    },
    "records.create": async (args, gone, act) => {
      const values = args[1];
      if (!isPlainObject(values) || args.length > 2) throw new BridgeCallError("door_refused", "A create sends the values of the record.");
      return coreWrite(args[0], "create", { values }, act, gone);
    },
    "door.read": (args, gone) => {
      const source = readSource(args[0]);
      // STU-CF-R3: an invented action fails loud. The frame logs the reason (`frameDoor`).
      const unknown = opts.door.vet?.(source.action);
      if (unknown) throw new BridgeCallError("door_refused", unknown);
      return reads.run(async () => {
        let rows: Row[];
        try {
          rows = await opts.door.read(source);
        } catch (err) {
          throw doorRefusal(err);
        }
        // Nobody waits for this answer, so measure nothing.
        if (gone.aborted) throw gone.reason;
        if (jsonBytes(rows) > lim.output_bytes) throw new BridgeCallError("limit_exceeded");
        return rows;
      }, gone);
    },
    "door.run": async (args, gone) => {
      const { action, args: body } = runArgs(args);
      // STU-CF-R3 (task 5554): an invented action fails loud, before the member is asked.
      const unknown = opts.door.vet?.(action);
      if (unknown) throw new BridgeCallError("door_refused", unknown);
      return card(action, body, gone);
    },
    // STU-CF-R3 A2. The writes of an object of the app: direct after a click, else the card.
    "data.create": async (args, gone, act) => {
      const object = objectName(args[0]);
      const values = args[1];
      if (!isPlainObject(values) || args.length > 2) throw new BridgeCallError("door_refused", "A create sends the values of the record.");
      return oneWrite({ object, verb: "create", data: values }, act, gone);
    },
    "data.update": async (args, gone, act) => {
      const object = objectName(args[0]);
      const id = recordId(args[1]);
      const values = args[2];
      if (!isPlainObject(values) || args.length > 3) throw new BridgeCallError("door_refused", "An update sends the id and the values that change.");
      return oneWrite({ object, verb: "update", id, data: values }, act, gone);
    },
    "data.remove": async (args, gone, act) => {
      const object = objectName(args[0]);
      const id = recordId(args[1]);
      if (args.length > 2) throw new BridgeCallError("door_refused", "A remove names the id of one record.");
      return oneWrite({ object, verb: "delete", id }, act, gone);
    },
    "data.batch": async (args, gone, act) => {
      const object = objectName(args[0]);
      const list = args[1];
      if (!Array.isArray(list) || args.length > 2) throw new BridgeCallError("door_refused", BATCH_OP_REASON);
      if (list.length > BATCH_MAX) throw new BridgeCallError("door_refused", BATCH_CAP_REASON);
      if (list.length === 0) throw new BridgeCallError("door_refused", BATCH_OP_REASON);
      const ops = list.map((raw, i) => batchOp(object, raw, i));
      await viewer();
      if (!act) throw new BridgeCallError("door_refused", BATCH_CLICK_REASON);
      const out = await direct(ops, gone);
      return sized({ ok: true, writes: out.writes }, gone);
    },
    // STU-CF-R3 C. ONE model call as the viewer, in a click only. The answer is plain text.
    "screen.ai": async (args, gone, act) => {
      const request = aiRequest(args);
      await viewer();
      // `act` is the click guard that `run` read as the message arrived.
      if (!act) throw new BridgeCallError("door_refused", AI_CLICK_REASON);
      const host = opts.sdk as ScreenSdkHost;
      if (!host.ai) throw new BridgeCallError("door_refused", SDK_OFF_REASON);
      const out = await aiCalls.run(async () => {
        try {
          return await host.ai!(request);
        } catch (err) {
          throw doorRefusal(err);
        }
      }, gone);
      const text = typeof out?.text === "string" ? out.text : "";
      const used = out?.usage ?? { tokens_in: 0, tokens_out: 0 };
      return sized({ text, usage: { tokens_in: used.tokens_in, tokens_out: used.tokens_out } }, gone);
    },
    // STU-CF-R3 D. ONE file into a file field of a record of the app, as the viewer, in a click only.
    "files.upload": async (args, gone, act) => {
      if (args.length !== 4) throw new BridgeCallError("door_refused", FILE_ARGS_REASON);
      const object = objectName(args[0]);
      const id = recordId(args[1]);
      const field = args[2];
      if (typeof field !== "string" || !OBJECT_NAME.test(field)) throw new BridgeCallError("door_refused", FILE_ARGS_REASON);
      const file = fileArg(args[3]);
      if (!fileNameOk(file.name)) throw new BridgeCallError("door_refused", FILE_NAME_REASON);
      if (file.size > FILE_MAX_BYTES) throw new BridgeCallError("door_refused", FILE_SIZE_REASON);
      if (file.size === 0) throw new BridgeCallError("door_refused", FILE_EMPTY_REASON);
      await viewer();
      // `act` is the click guard that `run` read as the message arrived.
      if (!act) throw new BridgeCallError("door_refused", FILE_CLICK_REASON);
      const host = opts.sdk as ScreenSdkHost;
      if (!host.upload) throw new BridgeCallError("door_refused", SDK_OFF_REASON);
      const out = await uploads.run(async () => {
        const bytes = await file.read();
        if (gone.aborted) throw gone.reason;
        if (bytes.byteLength > FILE_MAX_BYTES) throw new BridgeCallError("door_refused", FILE_SIZE_REASON);
        try {
          return await host.upload!({ object, id, field, name: file.name, bytes });
        } catch (err) {
          throw doorRefusal(err);
        }
      }, gone);
      const f = out.file;
      return sized({ ok: true, file: { id: f.id, name: f.name, mime: f.mime, size_bytes: f.size_bytes } }, gone);
    },
    "nav.open": async (args) => {
      const href = args[0];
      if (typeof href !== "string" || !isInAppPath(href)) {
        throw new BridgeCallError("door_refused", "A screen opens only a link inside the app.");
      }
      opts.navigate(href);
      return true;
    },
  };
  const run = async (call: BridgeCall): Promise<unknown> => {
    // STU-CF-R3 B2 review: read the click guard as the message arrives, before any await. A slow
    // session read must not push a real click out of its window. Each method gets the result.
    const act = clicked(call.act === true);
    if (disposed) throw new BridgeCallError("runtime_busy");
    const method = Object.hasOwn(methods, call.method) ? methods[call.method] : undefined;
    if (!method) throw new BridgeCallError("door_refused", "A screen has no such method.");
    if (!take()) throw new BridgeCallError("runtime_busy");
    // STU-CF-R3 D: the file of an upload has its own cap (FILE_MAX_BYTES), so only its first three args count here.
    const measured = call.method === "files.upload" && Array.isArray(call.args) ? call.args.slice(0, 3) : call.args;
    if (jsonBytes(measured) > lim.input_bytes) throw new BridgeCallError("limit_exceeded");
    const gone = new AbortController();
    live.add(gone);
    let timer: ReturnType<typeof setTimeout> | undefined;
    // STU-L1c D5 (audit H3): a `door.run` waits for the member, so it has its own limit. So does a
    // write of STU-CF-R3 A2 that can open the card.
    const seconds = CARD_METHODS.has(call.method) ? runSeconds(lim)
      : call.method === "screen.ai" ? AI_CALL_SECONDS
      : call.method === "files.upload" ? FILE_CALL_SECONDS : lim.call_seconds;
    const late = new Promise<never>((_, reject) => {
      timer = setTimeout(() => {
        const err = new BridgeCallError("timeout");
        gone.abort(err);
        reject(err);
      }, seconds * 1000);
    });
    try {
      return await Promise.race([method(call.args, gone.signal, act), late]);
    } finally {
      clearTimeout(timer);
      live.delete(gone);
    }
  };
  return Object.assign(run, {
    dispose: () => {
      if (disposed) return;
      disposed = true;
      for (const g of [...live]) g.abort(new BridgeCallError("runtime_busy"));
      live.clear();
      reads.dispose();
      writes.dispose();
      aiCalls.dispose();
      uploads.dispose();
    },
    stats: () => ({ ...reads.size(), disposed }),
  });
}

/**
 * The error part of a reply. A {@link BridgeCallError} carries its code, its
 * sentence and the reason of the door. Each other error keeps the plain message
 * that the App Runtime SDK has always read.
 */
export function bridgeErrorReply(err: unknown): { error: string; code?: StudioCodeError; reason?: string; index?: number } {
  if (err instanceof BridgeCallError) {
    return {
      error: err.message, code: err.code, ...(err.reason ? { reason: err.reason } : {}),
      ...(typeof err.index === "number" ? { index: err.index } : {}),
    };
  }
  return { error: err instanceof Error ? err.message : String(err) };
}

interface CcSdkRequest {
  __ccsdk: true;
  id: string;
  method: string;
  args: unknown[];
  /** STU-CF-R3 A2. The click claim of the screen SDK. */
  act?: unknown;
  slug?: string;
  mode?: string;
}

function isCcSdkRequest(data: unknown): data is CcSdkRequest {
  if (!data || typeof data !== "object") return false;
  const d = data as Record<string, unknown>;
  return (
    d.__ccsdk === true &&
    typeof d.id === "string" &&
    typeof d.method === "string" &&
    Array.isArray(d.args)
  );
}

/** A console notification surfaced to the page (Workshop console drawer). */
export interface CcConsoleEvent {
  level: string;
  message: string;
  stack?: string;
}

/** Fire-and-forget console notification from the frame (event, NO id). */
interface CcConsoleMessage extends CcConsoleEvent {
  __ccsdk: true;
  event: "console";
  slug?: string;
  mode?: string;
}

/** The screen SDK posts this on `pagehide`: its document is going (L1a fix round, P1-1). */
function isCcLeftMessage(data: unknown): boolean {
  if (!data || typeof data !== "object") return false;
  const d = data as Record<string, unknown>;
  return d.__ccsdk === true && d.event === "left";
}

/** The screen SDK posts this every `BEAT_EVERY_MS`: its document still runs (L1b D6). */
function isCcBeatMessage(data: unknown): boolean {
  if (!data || typeof data !== "object") return false;
  const d = data as Record<string, unknown>;
  return d.__ccsdk === true && d.event === "beat";
}

function isCcConsoleMessage(data: unknown): data is CcConsoleMessage {
  if (!data || typeof data !== "object") return false;
  const d = data as Record<string, unknown>;
  return (
    d.__ccsdk === true &&
    d.event === "console" &&
    typeof d.level === "string" &&
    typeof d.message === "string" &&
    (d.stack === undefined || typeof d.stack === "string")
  );
}

/**
 * A `cc.tools.call()` the app made that hit a destructive tool with no
 * remembered grant (backend 409 `confirmation_required`) — `args` is the
 * server-echoed, constraint-merged version, not necessarily what the app
 * originally sent.
 */
export interface CcToolConfirmRequest {
  tool: string;
  args: Record<string, unknown>;
}

/** The viewer's decision on a CcToolConfirmRequest. */
export interface CcToolConfirmDecision {
  approved: boolean;
  /** Persist this as a standing "always allow" grant for this app + tool. */
  remember: boolean;
}

/** Read an app-supplied path segment (table / key), rejecting non-strings. */
function seg(v: unknown, what: string): string {
  if (typeof v !== "string" || v.length === 0 || v.length > 200) {
    throw new Error(`invalid ${what}`);
  }
  return encodeURIComponent(v);
}

/**
 * The words of a refused App Runtime call, for the app to show.
 *
 * `error` first: a 429 answers `{error: "ai_budget_exhausted"}`. Then FastAPI's
 * `detail`, a string such as the 502 of an AI answer with no text (task
 * 1128). Without it the app saw only "HTTP 502". The status is the last resort.
 */
export function refusalText(body: unknown, status: number): string {
  if (body && typeof body === "object") {
    const { error, detail } = body as { error?: unknown; detail?: unknown };
    if (error !== undefined && error !== null) return String(error);
    if (typeof detail === "string" && detail) return detail;
  }
  return `HTTP ${status}`;
}

async function jsonOrThrow(res: Response): Promise<unknown> {
  const body: unknown = await res.json().catch(() => null);
  if (!res.ok) {
    throw new Error(refusalText(body, res.status));
  }
  return body;
}

/** Parse a JSON body, defaulting to `{}` on empty/invalid responses. */
async function readJsonBody(res: Response): Promise<Record<string, unknown>> {
  const body: unknown = await res.json().catch(() => null);
  return body && typeof body === "object" ? (body as Record<string, unknown>) : {};
}

/** 200 → `body.result`; any other status → throw `body.error` (or the status). */
async function toolResultOrThrow(res: Response): Promise<unknown> {
  const body = await readJsonBody(res);
  if (!res.ok) {
    throw new Error(typeof body.error === "string" ? body.error : `HTTP ${res.status}`);
  }
  return body.result ?? null;
}

/** Execute one SDK request against the App Runtime API (viewer's session). */
async function dispatch(
  slug: string,
  msg: CcSdkRequest,
  onToolConfirm?: (req: CcToolConfirmRequest) => Promise<CcToolConfirmDecision>
): Promise<unknown> {
  const base = `/api/apps/${encodeURIComponent(slug)}`;
  const [a0, a1, a2, a3] = msg.args;
  switch (msg.method) {
    case "user.me": {
      return jsonOrThrow(await fetch(`${base}/me`));
    }
    case "storage.list": {
      const table = seg(a0, "table");
      const opts = (a1 ?? {}) as { scope?: string };
      const qs = opts.scope === "user" ? "?scope=user" : "";
      const body = (await jsonOrThrow(
        await fetch(`${base}/data/${table}${qs}`)
      )) as { rows?: unknown[] };
      return body?.rows ?? body;
    }
    case "storage.get": {
      const table = seg(a0, "table");
      const key = seg(a1, "key");
      const res = await fetch(`${base}/data/${table}/${key}`);
      if (res.status === 404) return null;
      const row = await jsonOrThrow(res);
      // Row shape is {key, value, …} — resolve with the stored value.
      if (row && typeof row === "object" && "value" in row) {
        return (row as { value: unknown }).value;
      }
      return row;
    }
    case "storage.set": {
      const table = seg(a0, "table");
      const key = seg(a1, "key");
      const opts = (a3 ?? {}) as { scope?: string };
      await jsonOrThrow(
        await fetch(`${base}/data/${table}/${key}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            value: a2,
            ...(opts.scope ? { scope: opts.scope } : {}),
          }),
        })
      );
      return true;
    }
    case "storage.delete": {
      const table = seg(a0, "table");
      const key = seg(a1, "key");
      const res = await fetch(`${base}/data/${table}/${key}`, {
        method: "DELETE",
      });
      if (!res.ok && res.status !== 404) throw new Error(`HTTP ${res.status}`);
      return true;
    }
    case "ai.complete": {
      const opts = (a1 ?? {}) as Record<string, unknown>;
      const payload =
        Array.isArray(a0) ? { messages: a0, ...opts } : { prompt: a0, ...opts };
      // 429 {error:"ai_budget_exhausted"} surfaces as a rejection the app can
      // catch and render.
      return jsonOrThrow(
        await fetch(`${base}/ai/complete`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        })
      );
    }
    case "tools.call": {
      if (typeof a0 !== "string" || a0.length === 0 || a0.length > 200) {
        throw new Error("invalid tool");
      }
      const tool = a0;
      const args = (a1 ?? {}) as Record<string, unknown>;
      const url = `${base}/tools/${encodeURIComponent(tool)}`;
      const post = (payload: Record<string, unknown>) =>
        fetch(url, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });

      const first = await post({ args, confirm: false });
      if (first.status === 202) {
        // ACTION_BROKER_ENFORCE is on for this tool: sent to the Approvals
        // inbox, nothing executed yet. The app sees a truthy `queued` and
        // should treat that as "pending approval", not a normal result.
        const body = await readJsonBody(first);
        return {
          queued: true,
          action_id: typeof body.action_id === "string" ? body.action_id : null,
        };
      }
      if (first.status !== 409) {
        return toolResultOrThrow(first);
      }
      // 409 confirmation_required — first attempt at a destructive tool with
      // no remembered grant; nothing executed yet. A human decision happens
      // here, brokered by whatever page installed onToolConfirm (e.g. the
      // run page's bottom-right toast), before we ever re-POST.
      const body = await readJsonBody(first);
      if (body.error !== "confirmation_required") {
        throw new Error(typeof body.error === "string" ? body.error : `HTTP ${first.status}`);
      }
      if (!onToolConfirm) {
        throw new Error("No confirmation UI installed for this app");
      }
      // Server-echoed args are the constraint-merged, source-of-truth
      // version of what will actually run — use those, not the original
      // request args, for both the confirm prompt and the re-POST.
      const confirmArgs = (body.args as Record<string, unknown> | undefined) ?? args;
      const decision = await onToolConfirm({ tool, args: confirmArgs });
      if (!decision.approved) throw new Error("Denied");
      const second = await post({
        args: confirmArgs,
        confirm: true,
        remember: decision.remember,
      });
      return toolResultOrThrow(second);
    }
    default:
      throw new Error(`unknown method: ${msg.method}`);
  }
}

/** What the broker of one page reads at each message. */
export interface BridgeListenerOptions {
  slug: string;
  nonce: string;
  getFrame: () => HTMLIFrameElement | null;
  /** The callbacks of the page, read at each message, so a new identity never tears the listener down. */
  current: () => {
    dispatcher?: BridgeDispatcher;
    onConsoleEvent?: (e: CcConsoleEvent) => void;
    onToolConfirm?: (req: CcToolConfirmRequest) => Promise<CcToolConfirmDecision>;
    onFrameLeft?: () => void;
    onFrameBeat?: () => void;
  };
}

/**
 * The message listener of {@link useCcBridge}, without React, so a node test can
 * drive it. `dispose` stops each answer and disposes the dispatcher.
 *
 * An answer goes out only while its source is still the live frame of the page:
 * `getFrame()` must still return a frame whose window is that source (L1a fix
 * round, P1-1). A frame that left its document, or that went, gets no answer.
 */
export function createBridgeListener(opts: BridgeListenerOptions): { onMessage: (ev: MessageEvent) => void; dispose: () => void } {
  const { slug, nonce, getFrame } = opts;
  let disposed = false;
  function onMessage(ev: MessageEvent) {
    if (disposed) return;
    const data: unknown = ev.data;
    const cur = opts.current();
    if (isCcLeftMessage(data)) {
      if (acceptsFrameLeft(ev, { slug, nonce, frame: getFrame() })) cur.onFrameLeft?.();
      return;
    }
    // A beat counts only from the live frame, with its slug and its nonce (L1b D6).
    if (isCcBeatMessage(data)) {
      if (acceptsBridgeMessage(ev, { slug, nonce, frame: getFrame() })) cur.onFrameBeat?.();
      return;
    }
    if (!isCcConsoleMessage(data) && !isCcSdkRequest(data)) return;
    // The one gate (task 2433): own frame, own slug, own nonce.
    if (!acceptsBridgeMessage(ev, { slug, nonce, frame: getFrame() })) return;
    // Console notifications (no id) are not RPC — surface and stop.
    if (isCcConsoleMessage(data)) {
      cur.onConsoleEvent?.({
        level: data.level,
        message: data.message,
        ...(data.stack !== undefined ? { stack: data.stack } : {}),
      });
      return;
    }
    if (!isCcSdkRequest(data)) return;
    const source = ev.source;
    if (!source) return;

    // targetOrigin "*" is acceptable (and required) here: the app frame is a
    // sandboxed srcDoc WITHOUT allow-same-origin, so it has an opaque origin
    // ("null") that cannot be named as a targetOrigin. The reply still goes
    // only to that specific window (ev.source), which we captured above.
    const reply = (payload: { result?: unknown; error?: string; code?: string; reason?: string; index?: number }) => {
      try {
        (source as Window).postMessage({ __ccsdk: true, id: data.id, ...payload }, "*");
      } catch {
        // Frame may have been torn down — nothing to do.
      }
    };

    const run = cur.dispatcher
      ? cur.dispatcher({ method: data.method, args: data.args, act: data.act === true })
      : dispatch(slug, data, cur.onToolConfirm);
    // Answer only while that window is still the live frame of the page.
    const stillOurs = () => !disposed && (getFrame()?.contentWindow ?? null) === source;
    run
      .then((result) => {
        if (stillOurs()) reply({ result: result ?? null });
      })
      .catch((err: unknown) => {
        if (stillOurs()) reply(bridgeErrorReply(err));
      });
  }
  return {
    onMessage,
    dispose: () => {
      disposed = true;
      opts.current().dispatcher?.dispose?.();
    },
  };
}

/**
 * Install the parent-side `window.cc` broker for an app frame on this page.
 * Listens for `__ccsdk` requests, executes them against /api/apps/{slug}/…,
 * and posts the reply back to the requesting frame. Cleans up on unmount.
 *
 * It acts ONLY on a message from the window of `getFrame()` that names
 * `slug` and carries `nonce` ({@link acceptsBridgeMessage}, task 2433).
 * Every other window on the page — a chat artifact in the assistant panel
 * among them — gets no answer and causes no call.
 */
export function useCcBridge(
  slug: string,
  opts: {
    mode?: "draft" | "live";
    /** The nonce that {@link buildAppSrcDoc} wrote into this page's app frame. */
    nonce: string;
    /**
     * The app's own frame, read when a message arrives. Pass a stable
     * callback over the ref that `<SandboxedHtml iframeRef={…}>` fills, such
     * as `useCallback(() => frameRef.current, [])`.
     */
    getFrame: () => HTMLIFrameElement | null;
    /** Invoked for `event: "console"` notifications from the app frame. */
    onConsoleEvent?: (e: CcConsoleEvent) => void;
    /**
     * Invoked when a `cc.tools.call()` hits a destructive tool with no
     * remembered grant (backend 409 `confirmation_required`). Resolve with
     * the viewer's decision; ccBridge re-POSTs with `confirm:true` when
     * approved, or rejects the app's call with `Error("Denied")` otherwise.
     * Apps calling `cc.tools.call` when no callback is installed get a
     * clear `Error("No confirmation UI installed for this app")` instead of
     * hanging or silently no-oping.
     */
    onToolConfirm?: (req: CcToolConfirmRequest) => Promise<CcToolConfirmDecision>;
    /**
     * Runs each call (L1a D4). Absent, the broker runs the App Runtime
     * methods against `/api/apps/{slug}`. A custom screen passes
     * {@link screenDispatcher}, which serves `door.read` and `nav.open` only.
     * When the listener goes (an unmount, or a new slug, nonce or frame), the
     * broker calls its `dispose`, so no queued call runs for a frame that is gone.
     */
    dispatcher?: BridgeDispatcher;
    /**
     * Invoked when the frame says that its document goes (the `left` event of
     * the screen SDK, on `pagehide`). The page marks the frame dead.
     */
    onFrameLeft?: () => void;
    /**
     * Invoked at each `beat` of the live frame (L1b D6). The page kills a frame
     * that sends none for `BEAT_LIMIT_MS`.
     */
    onFrameBeat?: () => void;
  }
): void {
  const mode = opts.mode ?? "live";
  const nonce = opts.nonce;
  const getFrame = opts.getFrame;
  // Ref'd so a new callback identity never tears down the listener.
  const onConsoleEventRef = useRef(opts.onConsoleEvent);
  const onToolConfirmRef = useRef(opts.onToolConfirm);
  const dispatcherRef = useRef(opts.dispatcher);
  const onFrameLeftRef = useRef(opts.onFrameLeft);
  const onFrameBeatRef = useRef(opts.onFrameBeat);
  useEffect(() => {
    onConsoleEventRef.current = opts.onConsoleEvent;
    onToolConfirmRef.current = opts.onToolConfirm;
    dispatcherRef.current = opts.dispatcher;
    onFrameLeftRef.current = opts.onFrameLeft;
    onFrameBeatRef.current = opts.onFrameBeat;
  });
  useEffect(() => {
    const listener = createBridgeListener({
      slug,
      nonce,
      getFrame,
      current: () => ({
        dispatcher: dispatcherRef.current,
        onConsoleEvent: onConsoleEventRef.current,
        onToolConfirm: onToolConfirmRef.current,
        onFrameLeft: onFrameLeftRef.current,
        onFrameBeat: onFrameBeatRef.current,
      }),
    });
    window.addEventListener("message", listener.onMessage);
    return () => {
      window.removeEventListener("message", listener.onMessage);
      listener.dispose();
    };
  }, [slug, mode, nonce, getFrame]);
}
