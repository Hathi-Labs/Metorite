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

import { type RefObject, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";

import { isInAppPath } from "@/lib/inAppLink";
import { STUDIO_CODE_ERRORS, type StudioCodeError } from "@/lib/studio/codeErrors";
import { isConnectionFault, isCoreWrite } from "@/lib/studio/doorVet";
import { cleanMe, type ScreenMe } from "@/lib/studio/screenMe";
import { DEV_REASON_SOURCE, memberWordsByCode } from "@/lib/studio/screenMemberWords";
import { ASSET_NAME, type AssetBytes, isClickAction, type PageChanges, type Row, type StudioDataDoor, type StudioSource } from "@/lib/studio/dataDoor";
import { type HiddenMemory, hiddenStop, newHiddenMemory, noteHidden } from "@/lib/studio/hiddenMemory";
import { type Rights, type WriteVerb, maySet, mayWrite, readOnlyWords, wordsFor } from "@/lib/studio/memberCan";
import { BEAT_CHECK_MS, BEAT_EVERY_MS, createFrameWatch, type FrameWatch } from "@/lib/studio/frameWatch";
import { STUDIO_LIMITS } from "@/lib/studio/limits";
import { writeBody } from "@/lib/studio/outsideKit/writeBody";
import {
  BYTES_REASON, MAX_FILE_BYTES, fileRef, holdsBytes, pickRequest,
  type FileBytes, type FileRef, type PickRequest, type PickedFile, type UploadedFile,
} from "@/lib/studio/fileRef";
import { makeThumbnail } from "@/lib/studio/fileThumb";
import { acceptsFile } from "@/lib/studio/kit/fileDropModel";
import { fetchTransport } from "@/lib/maps/host";
import { MAP_FETCH_REASON, MAP_REQUEST_REASON, MapRequestError, requestPath, validRequest } from "@/lib/maps/requests";
import type { BoundaryName, MapRequest, MapTransport } from "@/lib/maps/types";
import { MAP_CREDITS } from "@/lib/maps/words";
import { PLACE_WORDS, placeRequestOf, type PlaceDoor } from "@/lib/maps/place";
import { ROUTE_WORDS, routeRequestOf, type RouteDoor } from "@/lib/maps/route";
import { PAGE_HOST_MOVE, type PageHostMoveDetail } from "@/lib/shell/pageHost";
import type { RouteRequest } from "@/lib/maps/types";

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
 * NONCE (task 2433, task 4899): every message to the parent carries the nonce
 * that the page wrote into THIS document. The parent's broker answers only its
 * own app frame AND only that nonce. App code is not trusted, so it must never
 * read the nonce. The SDK keeps it the same way as {@link SCREEN_SDK} does:
 *  - The script removes its own element first. {@link buildAppSrcDoc} puts the
 *    script in front of the bundle, so no app script runs before it.
 *  - The nonce lives only in this closure. No property of `window`, of `cc`,
 *    of `__ccTest` or of the DOM holds it.
 *  - The SDK takes the parent window and a bound `postMessage` at the start. An
 *    app that later sets `window.parent` never gets a message with the nonce.
 *  - Each message is one object literal. A setter that an app puts on
 *    `Object.prototype` never sees an object that holds the nonce.
 *  - On `pagehide` the SDK posts the event `left`. The page then marks the
 *    frame dead before the next document can load ({@link useAppFrame}). The
 *    listener runs in the capture phase, so app code cannot stop it (task 5805).
 *  - The SDK posts the event `beat` at once and then every `BEAT_EVERY_MS`
 *    (task 5805). An app that calls `document.open()` erases the `pagehide`
 *    listener, but not this timer. The page kills a frame with no `beat` for
 *    `BEAT_LIMIT_MS` ({@link createAppFrameGate}).
 * The listener below takes a reply or a test request only from that parent.
 */
const CC_SDK = `
<script>
  (function () {
    var me = document.currentScript;
    if (me && me.parentNode) me.parentNode.removeChild(me);
    me = null;
    var P = window.parent;
    var send = Function.prototype.bind.call(P.postMessage, P);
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
          send(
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
      if (ev.source !== P) return;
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
    // The document goes: tell the page, so it stops the frame (task 4899). The
    // capture flag (task 5805): at the window, each capture listener runs before
    // each other listener, and this one is the first. So an app listener that
    // calls stopImmediatePropagation cannot stop the left event.
    window.addEventListener("pagehide", function () {
      try { send({ __ccsdk: true, event: "left", slug: SLUG, mode: MODE, nonce: NONCE }, "*"); } catch (e) {}
    }, true);
    // The beat (task 5805, as L1b D6 for a screen). An app that calls
    // document.open() erases the pagehide listener, but not this timer. When
    // the frame moves on, the timer stops with its window, and the page kills
    // a frame with no beat for BEAT_LIMIT_MS (frameWatch.ts).
    var every = setInterval;
    function beat() {
      try { send({ __ccsdk: true, event: "beat", slug: SLUG, mode: MODE, nonce: NONCE }, "*"); } catch (e) {}
    }
    beat();
    every(beat, __BEAT_MS__);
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
        // One literal, never a later write: a setter that an app puts on
        // Object.prototype must never see an object that holds the nonce.
        send(stk
          ? { __ccsdk: true, event: "console", level: level, message: msg, stack: stk, slug: SLUG, mode: MODE, nonce: NONCE }
          : { __ccsdk: true, event: "console", level: level, message: msg, slug: SLUG, mode: MODE, nonce: NONCE }, "*");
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
        send({ __ccsdk: true, id: d.id, result: result }, "*");
      } catch (e) {
        send(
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
 * A doctype after only whitespace and comments (task 5805). A script before the
 * doctype puts the frame in quirks mode, so the SDK goes after it. A comment ends
 * where the HTML parser ends it: `<!-->` and `<!--->` are whole comments, and
 * `--!>` closes one too. The body of a comment never holds its end, so a
 * backtrack cannot pass over an app script.
 */
const LEADING_DOCTYPE = /^(?:\s|<!--(?!-?>)(?:(?!--!?>)[\s\S])*--!?>)*<!doctype[^>]*>/i;

/**
 * Prepend the `window.cc` SDK to an app bundle, so it is the FIRST script of
 * the document (task 4899). It runs, removes its element and hides the nonce
 * before any app script can run. A leading `<!doctype>` stays first, so a
 * frame that takes the bundle as it is (the test runner) keeps its mode. Only
 * whitespace and comments can come before that doctype ({@link LEADING_DOCTYPE}). The
 * result is fed to <SandboxedHtml> (which supplies the sandbox + CSP).
 */
export function buildAppSrcDoc(
  bundleHtml: string,
  opts: BuildAppSrcDocOpts
): string {
  // Function replacers: a `$` in a value must stay a `$` (String.replace
  // reads `$&` and `$'` in a replacement STRING as patterns).
  const sdk = CC_SDK.replace("__SLUG__", () => safeScriptJson(opts.slug))
    .replace("__MODE__", () => safeScriptJson(opts.mode))
    .replace("__NONCE__", () => safeScriptJson(opts.nonce))
    .replace("__BEAT_MS__", () => String(BEAT_EVERY_MS));
  // Never after the bundle's own <head>: a script in front of it ran first.
  const doctype = LEADING_DOCTYPE.exec(bundleHtml);
  const at = doctype ? doctype[0].length : 0;
  return bundleHtml.slice(0, at) + sdk + bundleHtml.slice(at);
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
 * STU-L1c D2: `window.cc.door` holds `read` and `run`. STU-FILE Q6 (task 5775) adds `pickFile`, `file` and
 * `download`, only for an org on STUDIO_FILE_UPLOAD_ORGS ({@link FILE_SDK}). Each of the three posts only the named keys of its argument, so no method takes bytes from the
 * frame: the PARENT opens the picker, reads the file and uploads it. `pickFile` waits for `pick_seconds`.
 * `run(action, args)` posts `door.run` with those two values only. The parent adds
 * `ask=1` and draws a card (D4), so the frame cannot name a `request_id`, a view or
 * a query key. A `door.run` waits for at most `runSeconds` (300 s plus two calls), and
 * each other call for `call_seconds` (D5, audit H3, fix round P2).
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
__CF_VIEWER__    var TIMEOUT_MS = __TIMEOUT__;
    var APPROVAL_MS = __APPROVAL_TIMEOUT__;
__SF_PICK__    var seq = 0;
    var pending = Object.create(null);
__CF_WORDS__    function fail(code, message, reason) {
__CF_FAIL__      e.code = code;
      if (reason) e.reason = String(reason);
      return e;
    }
    function call(method, args, ms) {
      return new Promise(function (resolve, reject) {
        var id = "cc-screen-" + (++seq) + "-" + Date.now();
        var timer = setTimeout(function () {
          delete pending[id];
          reject(fail("timeout", __TIMEOUT_TEXT__));
        }, ms || TIMEOUT_MS);
        pending[id] = { resolve: resolve, reject: reject, timer: timer };
        try {
          send({ __ccsdk: true, id: id, method: method, args: args || [], slug: SLUG, mode: MODE, nonce: NONCE }, "*");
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
      if (d.error != null) p.reject(fail(d.code || "door_refused", d.error, d.reason));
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
    window.cc = Object.freeze({
      door: Object.freeze({
        read: function (source) { return call("door.read", [source]); },
        run: function (action, args) { return call("door.run", args === undefined ? [action] : [action, args], APPROVAL_MS); }__CF_DOOR____SF_FILES____SA_ASSET__
      })__CF_CC____SM_MAPS__
    });
  })();
</script>`;

/**
 * STU-MAPS MAPS-1a D2 and D4 (task 6291). The map methods of the SDK: `cc.maps.tile` and `cc.maps.openCredit`. They are
 * in the script only for an org on STUDIO_CODE_FIRST_ORGS with the `studio_maps` fact. Else the marker is empty, so the
 * script is main's, byte for byte. `tile` posts only the named keys of one request of the closed set, and the parent
 * checks each part. `openCredit` posts one string: the name of a credit, never a URL.
 */
const MAPS_SDK = `,
      // MAPS-1a D4: the lane of the map part. The parent checks the request, fetches it, and gives back the bytes.
      maps: Object.freeze({
        tile: function (r) { r = r || {}; return call("maps.tile", [{ kind: r.kind, z: r.z, x: r.x, y: r.y, name: r.name, stack: r.stack, start: r.start, ratio: r.ratio, ext: r.ext }]); },
        openCredit: function (name) { return call("maps.openCredit", [String(name)]); }__SM_ROUTE____SM_PLACE__
      })`;

/**
 * STU-MAPS MAPS-2 D6 (task 6250). The road route of the SDK: `cc.maps.route({points, profile})`. It is in the script
 * only with the `studio_maps_route` fact, through its own marker inside {@link MAPS_SDK}. Off, the marker is empty, so
 * the script is the script of MAPS-1a, byte for byte. It posts only the two named keys, and the parent checks each
 * point and keeps only its two numbers.
 */
const MAPS_ROUTE_SDK = `,
        route: function (q) { q = q || {}; return call("maps.route", [{ points: q.points, profile: q.profile }], __ROUTE_TIMEOUT__); }`;

/**
 * STU-MAPS MAPS-3b D2 (task 6452). The place lookup of the SDK: `cc.maps.place({q})`. It is in the script only with the
 * `studio_maps_place` fact, through its own marker inside {@link MAPS_SDK}, and it does not need the route fact. Off,
 * the marker is empty, so the script is the script of before, byte for byte. It posts only the key `q`.
 */
const MAPS_PLACE_SDK = `,
        place: function (r) { r = r || {}; return call("maps.place", [{ q: r.q }]); }`;

/**
 * STU-LAND (task 5554). The four parts of the SDK that STU-CF-R3 and R4 added, for an org on
 * STUDIO_CODE_FIRST_ORGS: `cc.me`, the member words of an error, `err.hint` and `cc.rendered`. Off, each marker
 * is filled with main's text, so the script is main's, byte for byte (`ccBridge.test.ts`).
 */
const CODE_FIRST_SDK: Readonly<Record<"CF_VIEWER" | "CF_WORDS" | "CF_FAIL" | "CF_DOOR" | "CF_CC", { on: string; off: string }>> = {
  CF_VIEWER: { on: "    // STU-CF-R4: the viewer, as the parent read it from its session. Two strings, and no other identity data.\n    var VIEWER = Object.freeze(__ME__);\n", off: "" },
  CF_WORDS: { on: "    var MEMBER_WORDS = __MEMBER_WORDS__;\n    var DEV_REASON = new RegExp(__DEV_REASON__, \"i\");\n    // STU-CF-R3: a screen shows err.message to a member. The sentence of the code is a note for the author and for Mira,\n    // so it moves to err.hint. The message is the plain reason of the door, or the member sentence of the code.\n", off: "" },
  CF_FAIL: { on: "      var r = reason ? String(reason).trim() : \"\";\n      var plain = code === \"door_refused\" && r && r.length <= 200 && !DEV_REASON.test(r);\n      var e = new Error(plain ? r : (Object.prototype.hasOwnProperty.call(MEMBER_WORDS, code) ? MEMBER_WORDS[code] : MEMBER_WORDS.door_refused));\n      e.hint = String(message);\n", off: "      var e = new Error(String(message));\n" },
  CF_DOOR: { on: ",\n        // Task 6459: how many changes this page can still send, and whether a card waits now. The parent counts them.\n        changes: function () { return call(\"door.changes\"); }", off: "" },
  CF_CC: { on: ",\n      // STU-CF-R4: the member who views the screen. A value, not a call: the parent puts it in at build time.\n      me: VIEWER,\n      // Task 5761: true only in the frame of the author check. The runtime then opens each tab and view once.\n      walk: __WALK__,\n      // STU-CF-R3: the runtime tells the page once what the first paint held. The page of the author check reads it.\n      rendered: function (painted, note) { postConsole(\"render\", (painted ? \"painted\" : \"blank\") + (note ? \": \" + String(note) : \"\"), null); }", off: "" },
};

/**
 * STU-FILE Q6 (tasks 5774 to 5777). The file methods of the SDK: `pickFile`, `file` and `download`. They are in the
 * script only for an org on STUDIO_CODE_FIRST_ORGS and on STUDIO_FILE_UPLOAD_ORGS. Else each marker is empty, so
 * `cc.door` has no file method, and the kit `FileField` says that the page takes no file.
 */
const FILE_SDK: Readonly<Record<"SF_PICK" | "SF_FILES", string>> = {
  SF_PICK: "    var PICK_MS = __PICK_TIMEOUT__;\n",
  SF_FILES: `,
        // STU-FILE Q6: the parent opens its picker for one field, reads the file and uploads it. Only the names go up.
        pickFile: function (o) { o = o || {}; return call("door.pickFile", [{ object: o.object, field: o.field, accept: o.accept }], PICK_MS); },
        file: function (r) { r = r || {}; return call("door.file", [{ object: r.object, record: r.record, field: r.field, id: r.id }]); },
        download: function (r) { r = r || {}; return call("door.download", [{ object: r.object, record: r.record, field: r.field, id: r.id }]); }`,
};

/**
 * STU-ART (task 6545). `cc.door.asset`: the bytes of a graphic of the app. It is in the script only for an org
 * on STUDIO_CODE_FIRST_ORGS and on STUDIO_ART_ORGS. Else `cc.door` has no `asset`, and `AppImage` draws its fallback.
 */
const ASSET_SDK = `,
        asset: function (name) { return call("door.asset", [name]); }`;

export interface BuildScreenSdkOpts {
  /** The id of the screen. The broker answers only this id ({@link acceptsBridgeMessage}). */
  slug: string;
  /** The page's bridge nonce ({@link newBridgeNonce}), the same value as for {@link useCcBridge}. */
  nonce: string;
  /**
   * STU-CF-R4. The viewer, for `cc.me`: the parent's own session, or the sample member of a preview door.
   * Only `email` and `name` go into the frame. With none, `cc.me` holds two empty strings.
   */
  me?: ScreenMe;
  /**
   * STU-LAND (task 5554). True for an org on STUDIO_CODE_FIRST_ORGS (the `studio_code_first` fact of the shell read).
   * Absent or false: the script is main's, with no `cc.me`, no `cc.rendered` and main's error message.
   */
  codeFirst?: boolean;
  /** Task 5761. The author check sets it. The runtime then opens each view of a ViewSwitcher or Tabs. */
  walk?: boolean;
  /**
   * STU-FILE. True when the org may also upload files (STUDIO_FILE_UPLOAD_ORGS, the `studio_file_upload` fact).
   * It does nothing without `codeFirst`. Absent or false: the script has no file method.
   */
  uploads?: boolean;
  /**
   * STU-ART. True for an org with the `studio_art` fact. It does nothing without `codeFirst`. Absent or false:
   * the script has no `cc.door.asset`.
   */
  art?: boolean;
  /**
   * STU-MAPS MAPS-1a D4. True for an org with the `studio_maps` fact. It does nothing without `codeFirst`. Absent or
   * false: `cc.maps` is absent ({@link MAPS_SDK}).
   */
  maps?: boolean;
  /**
   * STU-MAPS MAPS-2 D6. True for an org with the `studio_maps_route` fact. It does nothing without `maps`. Absent or
   * false: `cc.maps.route` is absent ({@link MAPS_ROUTE_SDK}).
   */
  mapsRoute?: boolean;
  /**
   * STU-MAPS MAPS-3b D1. True for an org with the `studio_maps_place` fact. It does nothing without `maps`, and it does
   * not need `mapsRoute`. Absent or false: `cc.maps.place` is absent ({@link MAPS_PLACE_SDK}).
   */
  mapsPlace?: boolean;
}

/**
 * The `<script>` of the screen SDK, for the body of a screen frame before the
 * runtime (`CustomScreen.tsx`). The values go in as JSON with each `<` escaped.
 * One pass fills each marker, so a value that holds a marker (a slug, a name) is never filled again.
 */
export function buildScreenSdk(opts: BuildScreenSdkOpts): string {
  const on = opts.codeFirst === true;
  const uploads = on && opts.uploads === true;
  const maps = on && opts.maps === true;
  const route = maps && opts.mapsRoute === true;
  const place = maps && opts.mapsPlace === true;
  const template = SCREEN_SDK
    .replace(/__(CF_VIEWER|CF_WORDS|CF_FAIL|CF_DOOR|CF_CC)__/g,
      (_m, k: keyof typeof CODE_FIRST_SDK) => (on ? CODE_FIRST_SDK[k].on : CODE_FIRST_SDK[k].off))
    .replace(/__(SF_PICK|SF_FILES)__/g, (_m, k: keyof typeof FILE_SDK) => (uploads ? FILE_SDK[k] : ""))
    .replace("__SA_ASSET__", on && opts.art === true ? ASSET_SDK : "")
    .replace("__SM_MAPS__", maps ? MAPS_SDK : "")
    .replace("__SM_ROUTE__", route ? MAPS_ROUTE_SDK : "")
    .replace("__SM_PLACE__", place ? MAPS_PLACE_SDK : "");
  const values: Record<string, string> = {
    SLUG: safeScriptJson(opts.slug),
    NONCE: safeScriptJson(opts.nonce),
    TIMEOUT: String(SCREEN_CALL_LIMITS.call_seconds * 1000),
    APPROVAL_TIMEOUT: String(runSeconds(SCREEN_CALL_LIMITS) * 1000),
    PICK_TIMEOUT: String(SCREEN_CALL_LIMITS.pick_seconds * 1000),
    ROUTE_TIMEOUT: String(SCREEN_CALL_LIMITS.route_seconds * 1000),
    BEAT_MS: String(BEAT_EVERY_MS),
    TIMEOUT_TEXT: safeScriptJson(STUDIO_CODE_ERRORS.timeout),
    MEMBER_WORDS: safeScriptJson(memberWordsByCode()),
    DEV_REASON: safeScriptJson(DEV_REASON_SOURCE),
    ME: safeScriptJson(cleanMe(opts.me)),
    WALK: opts.walk === true ? "true" : "false",
  };
  return template.replace(/__(SLUG|NONCE|TIMEOUT|APPROVAL_TIMEOUT|PICK_TIMEOUT|ROUTE_TIMEOUT|BEAT_MS|TIMEOUT_TEXT|MEMBER_WORDS|DEV_REASON|ME|WALK)__/g, (_m, k: string) => values[k]);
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
 *  - The App Runtime SDK ({@link CC_SDK}) does the same since task 4899. Its
 *    script is the first of the document, and it removes itself before app code
 *    runs. {@link useAppFrame} marks the frame dead at its second `load` or at its
 *    `left` event, and the page then unmounts it.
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
  constructor(code: StudioCodeError, reason?: string) {
    super(STUDIO_CODE_ERRORS[code]);
    this.name = "BridgeCallError";
    this.code = code;
    if (reason) this.reason = reason;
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
  /**
   * STU-L1e D6. A frame runs at most 30 click writes for each mount. After that, each `door.run` takes the
   * card path of L1c, with its own limit of 5.
   */
  click_writes_per_mount: 30,
  /** At most 2 reads at once for each frame. The gateway allows 3 for each org (`READERS_PER_ORG`). */
  reads_at_once: 2,
  /** At most 8 reads wait for a slot. The next one gets `runtime_busy` at once. */
  reads_waiting: 8,
  /** STU-FILE Q6. The parent refuses a picked file past this size before any read, with `limit_exceeded`. */
  upload_bytes: STUDIO_LIMITS.browser.upload_bytes,
  /** STU-FILE Q6. One `door.pickFile` waits this long for the member and the upload. */
  pick_seconds: STUDIO_LIMITS.browser.pick_seconds,
  /** STU-FILE Q6. A frame runs at most this many picks for each mount. The next one gets `runtime_busy`. */
  uploads_per_mount: STUDIO_LIMITS.browser.uploads_per_mount,
  /** STU-FILE Q6. `door.file` refuses more bytes than one stored file holds (`files_store.MAX_FILE_BYTES`). */
  file_bytes: MAX_FILE_BYTES,
  /**
   * STU-MAPS MAPS-1a D4. The lane `maps.tile` has its own bucket, so a map never takes from the 20 calls a second of
   * the door. The gateway lets a member make 1,200 tile calls a minute (D6), so its 429 is the real limit: the lane
   * gives that 429 and its `Retry-After` to the kit as the answer of the call.
   */
  map_calls_per_second: 60,
  /** At most 6 map calls run at once for each frame. */
  map_calls_at_once: 6,
  /** At most 64 map calls wait for a slot. The next one gets `runtime_busy` at once. */
  map_calls_waiting: 64,
  /**
   * At most 3,000 map fetches for each frame in any `map_window_seconds` (fix round 1 of the review). A hit of the
   * cache of the page fetches nothing, so it does not count. The window rolls, so a frame that reached the cap draws
   * again when its old fetches age out, and Try again works then. The next fetch gets `runtime_busy`.
   */
  map_fetches_per_window: 3_000,
  /** The window of `map_fetches_per_window`, in seconds. */
  map_window_seconds: 300,
  /** The answer cap of a tile, a glyph range and a sprite: the cap of the gateway (`STUDIO_LIMITS.browser`). */
  map_tile_bytes: STUDIO_LIMITS.browser.map_tile_bytes,
  /**
   * The answer cap of a boundary file. `countries.geojson` of 11c is 703,308 bytes, past the 512 KiB of a tile, and
   * the gateway serves the four files from disk with no cap of its own. So the lane takes a boundary file up to
   * 1 MiB. `ccBridge.test.ts` holds each built file under it.
   */
  map_boundary_bytes: 1_048_576,
  /**
   * STU-MAPS MAPS-2 D6 (task 6250). The lane `maps.route` has its own small bucket of 2 calls a second, so a route
   * never takes from the 20 calls a second of the door. One route runs at a time for each frame.
   */
  route_calls_per_second: 2,
  /** At most 100 routes for each mount. The next one gets `runtime_busy`. The gateway caps each member and each org. */
  routes_per_mount: 100,
  /**
   * The limit of one `maps.route`, in the SDK and the dispatcher (fix round 1). A route may wait in the one slot for
   * the running route: 15 s at the gateway for each, and a margin.
   */
  route_seconds: 45,
  /**
   * STU-MAPS MAPS-3b D3 (task 6452). The lane `maps.place` has its own bucket of 2 calls a second, so a lookup never
   * takes from the 20 calls a second of the door, and never from the route lane.
   */
  place_calls_per_second: 2,
  /** At most 300 lookups for each mount. The next one gets `runtime_busy`. The gateway caps each member and each org. */
  places_per_mount: 300,
});

/**
 * STU-L1c fix round P2. The limit of one `door.run` in the SDK and the dispatcher: the 300 s wait
 * for the member, plus the approve and the spend (one call each). The ask handler ends an ask that
 * is not committed at `approval_seconds`. So this limit never cuts a spend that runs after Approve.
 */
export function runSeconds(lim: { approval_seconds: number; call_seconds: number }): number {
  return lim.approval_seconds + 2 * lim.call_seconds;
}

/**
 * The bytes of the JSON of `value`, in UTF-8. With a `cap`, it stops as soon as the JSON must be longer than the cap,
 * and gives Infinity. A frame can post a small object whose JSON is huge: each level names one child twice, so 32
 * levels give 4 billion copies. The structured clone keeps the shared child, so only the JSON grows.
 */
export function jsonBytes(value: unknown, cap: number = Infinity): number {
  let least = 0;
  const over = {};
  try {
    // `least` never passes the real length: a key counts its characters and `"":`, and each value counts 1 or more.
    const text = JSON.stringify(value === undefined ? null : value, cap === Infinity ? undefined : function (this: unknown, key, v) {
      if (v !== undefined && typeof v !== "function" && typeof v !== "symbol") {
        least += (Array.isArray(this) || key === "" ? 0 : key.length + 3) + (typeof v === "string" ? v.length + 2 : 1);
        if (least > cap) throw over;
      }
      return v;
    });
    return new TextEncoder().encode(text ?? "null").length;
  } catch (err) {
    if (err === over) return Infinity;
    throw err;
  }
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

/**
 * A refusal of the door, as a screen call reads it (D4). A 503 says that the app is busy. CONN-1: a 503 of a connection of
 * the company keeps the sentence of the gateway, because the connection is down and the app is not busy.
 */
export function doorRefusal(err: unknown): BridgeCallError {
  if (err instanceof BridgeCallError) return err;
  const e = err as { name?: unknown; status?: unknown; message?: unknown; code?: unknown } | null;
  if (e && e.name === "DoorReadError" && e.status === 503 && !isConnectionFault(e.code)) return new BridgeCallError("runtime_busy");
  const reason = e && typeof e.message === "string" && e.message ? e.message : undefined;
  return new BridgeCallError("door_refused", reason);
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
 *
 * STU-L1e D4: `clicked` is true only when the dispatcher took a real click of the member for this call
 * ({@link ClickGate}). The handler then stores the create or the update at once, through `run` of the
 * door with a new key, and draws no card. The frame cannot set it.
 */
export type ScreenAskHandler = (
  action: string, args: Record<string, unknown>, gone: AbortSignal, clicked?: boolean,
) => Promise<unknown>;

/** STU-L1c D6a. The reason of a `door.run` in a host with no ask handler. */
export const NO_ASK_REASON = "This screen cannot ask for a change here.";
/** SHARE-1f-2. A write of a member who does not own the app, after the click ended. No card can store it. */
export const PRESS_AGAIN_REASON = "The save did not start in time. Press Save again.";
/** SHARE-1f-2. A second write of one press, after the first one was saved. A new press can send the first one again. */
export const SECOND_WRITE_REASON =
  "This change was not saved. The change before it was saved. Load the page again before you save, so that nothing is saved twice.";
/** SHARE-1f-2. A write that needs a card, for a member who does not own the app, in an org with no click writes. */
export const NO_CARD_REASON = "Nothing was saved. This screen cannot make this change for you. Ask the owner of the app to make it.";
/** SHARE-1f-2. The same for a delete. The role deletes, so the page of the record can do it, if the app has one. */
export const NO_DELETE_REASON =
  "Nothing was deleted. This screen cannot delete a record for you. Delete it on the page of the record, or ask the owner of the app.";
/** SHARE-1f-2. A write that names a field which the member does not set or does not read. `key` is its name in the app. */
export const closedKeyReason = (key: string): string =>
  `Nothing was saved. You cannot change the field ${key} on this screen. If your rights changed, load the page again.`;
/** SHARE-1f-2. A write after the rights changed. The screen can hold an empty value that the member never saw. */
export const OLD_SCREEN_REASON =
  "Nothing was saved. The page is older than your rights in this app. Load the page again, and then make the change.";
/** STU-FILE Q6. The reason of a `door.pickFile` in a host with no picker. */
export const NO_PICKER_REASON = "This screen cannot pick a file here.";
/** STU-FILE Q6. The reason of a `door.file` or a `door.download` on a door that reads no file. */
export const NO_FILE_REASON = "This screen cannot open a file here.";
/** STU-FILE Q6. The reason of a picked file that the `accept` of the pick does not take. */
export const ACCEPT_REASON = "This field does not take that type of file.";

/**
 * STU-FILE Q6. The picker of the parent page, for one screen frame. `CustomScreen` owns it: a hidden
 * `<input type="file">` of the parent, and the fallback button "Choose a file for <field> in <app>".
 */
export interface ScreenFilePicker {
  /**
   * Open the native picker for one field AT ONCE, before any wait: the click in the frame gave the parent
   * transient activation for a short time. Resolve with the file, or null for a cancel. When `gone` aborts,
   * drop the pick and its button.
   */
  pick(req: PickRequest, gone: AbortSignal): Promise<File | null>;
}

/**
 * STU-FILE Q6. An answer that MOVES its buffers to the frame: the listener posts it with a transfer list,
 * so the parent keeps no copy. Only the file methods of a screen give one.
 */
export class TransferAnswer {
  constructor(readonly value: unknown, readonly transfer: Transferable[]) {}
}

/**
 * STU-FILE Q6. Save the bytes of a file to the disk of the member: a hidden link of the parent with a
 * `blob:` URL of this origin and the `download` attribute. The frame has `allow-scripts` only, so it
 * cannot start a download itself. The Blob is `application/octet-stream`, never the type of the file:
 * a `blob:` URL of this origin carries no `Content-Security-Policy: sandbox` and no `nosniff`, so the
 * browser must never render it. The name of the download keeps the extension.
 */
export function saveBytes(file: FileBytes): () => void {
  const url = URL.createObjectURL(new Blob([file.bytes], { type: "application/octet-stream" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = file.name || "file";
  a.rel = "noopener";
  a.style.display = "none";
  document.body.appendChild(a);
  a.click();
  a.remove();
  let live = true;
  const revoke = () => {
    if (!live) return;
    live = false;
    URL.revokeObjectURL(url);
  };
  setTimeout(revoke, 60_000);
  return revoke;
}

/** STU-FILE Q6 (verifier P2-2). The most `blob:` URLs of downloads that one frame keeps alive. */
export const LIVE_DOWNLOADS = 2;
/** STU-FILE Q6. The reason of a download that no click of the member started. */
export const DOWNLOAD_CLICK_REASON = "A download starts only from a click in the screen.";

/**
 * True while the page has the transient activation of a click. A click in the frame gives it to the parent too.
 * A browser with no `navigator.userActivation` cannot tell, so it allows the download.
 */
export function hasActivation(): boolean {
  const ua = typeof navigator !== "undefined" ? (navigator as { userActivation?: { isActive: boolean } }).userActivation : undefined;
  return ua ? ua.isActive : true;
}

/**
 * STU-L1e D3 (task 6191). The span of one activation of the page, in ms. It is longer than the transient
 * activation of each browser (5 s in Chromium and Firefox), so a live activation started after a stamp that
 * is older than the span.
 */
export const CLICK_SPAN_MS = 6_000;

/**
 * STU-L1e D2. True only while the PARENT page has the transient activation of a real input of the member, as
 * `navigator.userActivation.isActive` says. A click in a frame gives it to the parent too, and screen code
 * cannot make one (`el.click()` and `dispatchEvent` give none). A browser with no `navigator.userActivation`
 * cannot tell, so it FAILS CLOSED. Never use {@link hasActivation} for a write: it allows such a browser.
 */
export function parentActivation(): boolean {
  const ua = typeof navigator !== "undefined"
    ? (navigator as { userActivation?: { isActive?: unknown } }).userActivation : undefined;
  return !!ua && ua.isActive === true;
}

/**
 * STU-L1e D3. One write for each activation of the page. The parent cannot consume an activation, so the gate
 * keeps the time of its last use. `take` passes only while an activation is live AND at least the span has
 * gone since that time, so that activation began after the last use.
 */
export interface ClickGate {
  /** True once for each activation: it is live now, and it began after the last use. A true answer uses it. */
  take(): boolean;
  /** Use the activation that is live now, with no write: the mount of a frame, or the end of a card. */
  stamp(): void;
}

export interface ClickGateOptions {
  /** For a test. Default: {@link parentActivation}. */
  activation?: () => boolean;
  /** For a test. Default: `performance.now`, a clock that never goes back. */
  now?: () => number;
  /** For a test. Default: {@link CLICK_SPAN_MS}. */
  spanMs?: number;
}

/** STU-L1e D3. A gate of its own. The page shares one, {@link pageClickGate}. */
export function createClickGate(opts: ClickGateOptions = {}): ClickGate {
  const active = opts.activation ?? parentActivation;
  const now = opts.now ?? (() => performance.now());
  const span = opts.spanMs ?? CLICK_SPAN_MS;
  let usedAt = -Infinity;
  return {
    take() {
      if (!active()) return false;
      const t = now();
      if (t - usedAt < span) return false;
      usedAt = t;
      return true;
    },
    stamp() {
      if (active()) usedAt = now();
    },
  };
}

let pageGate: ClickGate | null = null;

/**
 * STU-L1e D3. The ONE gate of this page. Each screen frame of the page uses it, because one click activates the
 * whole page: two cells on one page get one write from one click.
 */
export function pageClickGate(): ClickGate {
  if (!pageGate) pageGate = createClickGate();
  return pageGate;
}

/** The ref of a file call, or `door_refused` with the sentence of the path rule. */
function refOf(raw: unknown): FileRef {
  try {
    return fileRef(raw);
  } catch (err) {
    throw new BridgeCallError("door_refused", err instanceof Error ? err.message : undefined);
  }
}

// MAPS-1a D4. The two reasons of the lane live in `lib/maps/requests.ts`, so the kit of a frame reads them too.
export { MAP_FETCH_REASON, MAP_REQUEST_REASON };
/** MAPS-1a D2. The reason of a credit that is not one of the 4 credits of the map part (`MAP_CREDITS`). */
export const CREDIT_REASON = "A map opens only one of its own credit links.";
/** MAPS-1a D2. The reason of a credit that no click in the screen asked for. */
export const CREDIT_CLICK_REASON = "A credit link opens only from a click in the screen.";
/** MAPS-2 D6. The reason of a route request outside the grammar of D3. Plain words, so the screen shows them. */
export const ROUTE_REQUEST_REASON = ROUTE_WORDS.bad;
/** MAPS-2 D6. The reason of a route on a page whose door gives no route. */
export const NO_ROUTE_REASON = ROUTE_WORDS.noRoute;
/** MAPS-2 D6 (fix round 1). The answer of a waiting route that a newer route of the frame replaced. */
export const ROUTE_REPLACED_REASON = ROUTE_WORDS.replaced;
/** MAPS-3b D3. The reason of a place request outside the grammar of MAPS-3a D2. Plain words, so the screen shows them. */
export const PLACE_REQUEST_REASON = PLACE_WORDS.bad;
/** MAPS-3b D5. The reason of a lookup on a page whose door gives no place. */
export const NO_PLACE_REASON = PLACE_WORDS.noPlace;

/**
 * MAPS-1a D4. One map request from a frame, checked part by part before any fetch. The kind names the keys that it
 * reads, and no other key goes on. A part outside the closed set is `door_refused`.
 */
export function mapRequestOf(raw: unknown): MapRequest {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) throw new BridgeCallError("door_refused", MAP_REQUEST_REASON);
  const r = raw as Record<string, unknown>;
  let req: MapRequest | null = null;
  if (r.kind === "tile") req = { kind: "tile", z: r.z as number, x: r.x as number, y: r.y as number };
  else if (r.kind === "boundary") req = { kind: "boundary", name: r.name as BoundaryName };
  else if (r.kind === "glyph") req = { kind: "glyph", stack: r.stack as string, start: r.start as number };
  else if (r.kind === "sprite") req = { kind: "sprite", name: r.name as "light" | "dark", ratio: r.ratio as 1 | 2, ext: r.ext as "json" | "png" };
  if (!req || !validRequest(req)) throw new BridgeCallError("door_refused", MAP_REQUEST_REASON);
  return req;
}

/** MAPS-1a D4. The memory cache of the map answers of one page, keyed by the path of the request. */
export interface MapCache {
  get(key: string): ArrayBuffer | undefined;
  set(key: string, bytes: ArrayBuffer): void;
  readonly bytes: number;
}

/** A cache of at most `maxBytes`. It keeps a copy of each answer, and a read gives a new copy: the copy moves to a frame. */
export function createMapCache(maxBytes: number): MapCache {
  const map = new Map<string, ArrayBuffer>();
  let bytes = 0;
  return {
    get(key) {
      const hit = map.get(key);
      if (!hit) return undefined;
      map.delete(key);
      map.set(key, hit);
      return hit.slice(0);
    },
    set(key, value) {
      if (value.byteLength > maxBytes) return;
      const old = map.get(key);
      if (old) {
        map.delete(key);
        bytes -= old.byteLength;
      }
      map.set(key, value.slice(0));
      bytes += value.byteLength;
      for (const [k, v] of map) {
        if (bytes <= maxBytes) break;
        map.delete(k);
        bytes -= v.byteLength;
      }
    },
    get bytes() {
      return bytes;
    },
  };
}

/** MAPS-1a D4. The bytes of the one map cache of a page: 32 MiB. The frames of one page share it. */
export const MAP_CACHE_BYTES = 32 * 1024 * 1024;
let pageCache: MapCache | null = null;
/** The one map cache of the page. */
export function pageMapCache(): MapCache {
  pageCache ??= createMapCache(MAP_CACHE_BYTES);
  return pageCache;
}

/** MAPS-1a D2. Open a fixed credit `href` in a new tab of the parent, with no handle back to this page. */
export function openNoOpener(href: string): void {
  window.open(href, "_blank", "noopener,noreferrer");
}

export interface ScreenDispatcherOptions {
  /**
   * The door of the viewer: `createRealDoor` on a page of an app, `makeSampleDoor` in a preview. STU-MAPS MAPS-2 D6:
   * its `route` (`RouteDoor`) answers `maps.route`. Only the real door asks the route service. MAPS-3b D5: its `place`
   * (`PlaceDoor`) answers `maps.place` in the same way.
   */
  door: StudioDataDoor & RouteDoor & PlaceDoor;
  /**
   * STU-L1c D6a. The ask handler of the cell. With none, `door.run` gets `door_refused` and opens no
   * request. Only `CodeScreenCell` passes one.
   */
  ask?: ScreenAskHandler;
  /** Opens an in-app href in the parent, such as `router.push`. */
  navigate: (href: string) => void;
  /** STU-FILE Q6. The picker of the parent. With none, `door.pickFile`, `door.file` and `door.download` get `door_refused`. */
  picker?: ScreenFilePicker;
  /** STU-FILE Q6. The thumbnail of a picked file. Default: `makeThumbnail` (a Worker of the parent). */
  thumbnail?: (file: Blob) => Promise<ArrayBuffer | null>;
  /**
   * STU-FILE Q6. Save the bytes of a file to the disk. Default: {@link saveBytes}. It may give back a function that
   * frees the `blob:` URL. The dispatcher keeps at most {@link LIVE_DOWNLOADS} alive, and frees each one at dispose.
   */
  save?: (file: FileBytes) => (() => void) | void;
  /** STU-FILE Q6. True while the page has the activation of a click. Default: {@link hasActivation}. */
  activation?: () => boolean;
  /**
   * STU-L1e D1 and D4. True when the org is on STUDIO_SCREEN_CLICK_WRITES_ORGS (the `studio_screen_click_writes`
   * fact). Then a `door.run` of a create or an update that a real click started goes to the ask handler with
   * `clicked`, and the cell stores it at once. Absent or false: each `door.run` is as in L1c.
   */
  clickWrites?: boolean;
  /**
   * SHARE-1f-2. What the member may write now. With `can`, no ask of an object write goes out, because the gateway refuses
   * it for a viewer, and the count of changes holds no card. A core write (BRAIN-8c) still asks, and `cards` counts it. No `can` (the owner, or the flag off) changes nothing.
   */
  rights?: () => Rights | undefined;
  /** SHARE-1f-2. What the document of this frame could not show. It outlives a dispatcher (`CustomScreen`). Default: a new one. */
  hidden?: HiddenMemory;
  /** STU-L1e D3. The gate of one write for each activation. Default: {@link pageClickGate}. */
  clickGate?: ClickGate;
  /**
   * STU-MAPS MAPS-1a D4. True for an org with the `studio_maps` fact. Then the frame may call `maps.tile` and
   * `maps.openCredit`. Absent or false: each gets "A screen has no such method."
   */
  maps?: boolean;
  /** MAPS-1a D4. Gets the bytes of one map request. Default: `fetchTransport` (`lib/maps/host.ts`), the BFF paths. */
  mapFetch?: MapTransport;
  /** MAPS-1a D4. The memory cache of the map answers. Default: the one cache of the page ({@link pageMapCache}). */
  mapCache?: MapCache;
  /** MAPS-1a D2. Opens one fixed credit `href` with `noopener`. Default: {@link openNoOpener}. */
  openUrl?: (href: string) => void;
  /**
   * STU-MAPS MAPS-2 D6 (task 6250). True for an org with the `studio_maps_route` fact. It does nothing without `maps`.
   * Then the frame may call `maps.route`, and the parent asks `door.route`. Absent or false: "A screen has no such
   * method."
   */
  mapsRoute?: boolean;
  /**
   * STU-MAPS MAPS-3b D1 (task 6452). True for an org with the `studio_maps_place` fact. It does nothing without `maps`,
   * and it does not need `mapsRoute`. Then the frame may call `maps.place`, and the parent asks `door.place`.
   */
  mapsPlace?: boolean;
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

/** STU-ART. The names of the manifest key `assets` (`studio_manifest.py` MAX_NAMES), and the calls of a second. */
const ASSET_NAMES_MAX = 40;
const ASSET_CALLS_PER_SECOND = 40;

const OBJECT_WRITE = /^object:([a-z][a-z0-9_]{0,47})\.(create|update|delete)$/;

/**
 * SHARE-1f-2. A refusal as a screen shows it to `who`, a viewer with `can`. The server puts the name of a field in
 * backticks, and the frame reads a backtick as a note for the author (`DEV_REASON_SOURCE`). So the marks go.
 * ⚠️ Write it as an escape here, because a lone backtick blinds the reader of `tests/unit/test_chat_parity.py`.
 */
function plainRefusal(err: unknown, who: Rights): unknown {
  return err instanceof BridgeCallError && err.reason
    ? new BridgeCallError(err.code, wordsFor(who, err.reason).split("\u0060").join("")) : err;
}

/**
 * The dispatcher of one screen frame (L1a D4). The methods table holds
 * `door.read`, `door.run` (STU-L1c D2) and `nav.open` only. A `door.run` goes to
 * the ask handler of the cell, never to `door.run` of the door. One ask runs at a time, at most `asks_per_mount` run for the frame, and
 * each waits at most `runSeconds` (D5). The ask handler holds the 300 s wait itself. `dispose` aborts an open ask, and the
 * handler then declines its request (D6).
 *
 * STU-L1e D4 (task 6191): with `clickWrites`, a `door.run` of an object create or update goes to the handler
 * with `clicked` only when no card is open, the mount has a click write left, and the gate takes a live
 * activation of the parent. The gate reads the activation when the message comes, before any wait. Each other
 * call keeps the card. The gate is stamped at the mount and at the end of each card, so the click that brought
 * the member to the page, or a click on Approve or Decline, never stores a write. Each call passes the limits of §19.10:
 * 20 calls a second, arguments at most 1 MiB, an answer at most 4 MiB, 30 s,
 * and at most 2 reads at once. At most 8 reads wait, and a read that times out
 * leaves the queue and never runs (P1-2). Each refusal is a
 * {@link BridgeCallError}.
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
  // STU-L1e D3 and D6. The gate of the page, and the click writes of this frame. The activation that is live at
  // the mount (the click that opened the page) stores no write.
  const clickWrites = opts.clickWrites === true;
  const gate = clickWrites ? (opts.clickGate ?? pageClickGate()) : null;
  gate?.stamp();
  let clicks = 0;
  // SHARE-1f-2. The rights of a member who does not own the app, or null for each other member.
  // What the document of the frame could not show since it loaded (`hiddenMemory.ts`). The page owns it.
  const memory = opts.hidden ?? newHiddenMemory();
  const viewer = (): Rights | null => {
    const who = opts.rights?.();
    if (!who?.can) return null;
    noteHidden(memory, who);
    return who;
  };
  viewer();
  /**
   * The refusal of a write of `data`, or null. It is about lost values and plain words, and the door decides the rest.
   * An update stops at a key whose stored value the screen could not show, because the door takes an unchanged value of
   * each other closed key. It stops at a line under a closed lines key too: the door takes no such line, also with no
   * change, and the rights of the page can be old. A create has nothing to lose, so only a closed key with a value stops there. The door
   * drops `null` there, and "" of an optional field with no level. An undefined value never leaves the page.
   */
  const shutKey = (who: Rights, object: string, verb: string, data: unknown): BridgeCallError | null => {
    for (const [key, value] of data && typeof data === "object" && !Array.isArray(data) ? Object.entries(data) : []) {
      if (value === undefined) continue;
      const blank = value === null || (typeof value === "string" && !value.trim());
      const child = who.childOf?.[`${object}.${key}`];
      const shut = !maySet(who, object, key) && (verb === "create" ? !blank : !!child && Array.isArray(value) && value.length > 0);
      const stop = shut ? "closed" : verb === "create" ? null : hiddenStop(memory, who, object, key);
      if (stop) return new BridgeCallError("door_refused", stop === "old" ? OLD_SCREEN_REASON : closedKeyReason(key));
      for (const line of child && Array.isArray(value) ? value as ({ id?: unknown; data?: unknown } | null)[] : []) {
        const no = shutKey(who, child!, line?.id !== undefined ? "update" : "create", line?.data);
        if (no) return no;
      }
    }
    return null;
  };
  /**
   * The data of a write with no empty list of a closed key in a new record or a new line: the door refuses that list, and
   * it holds no value. An update keeps its own lists. The answer is `data` itself when nothing leaves it.
   */
  const noEmptyLists = (who: Rights, object: string, verb: string, data: unknown): unknown => {
    if (!data || typeof data !== "object" || Array.isArray(data)) return data;
    const all = Object.entries(data);
    const kept = all.flatMap(([key, v]): [string, unknown][] => {
      if (!Array.isArray(v)) return [[key, v]];
      if (verb === "create" && v.length === 0 && !maySet(who, object, key)) return [];
      const child = who.childOf?.[`${object}.${key}`];
      if (!child) return [[key, v]];
      const lines = v.map((line: { id?: unknown; data?: unknown } | null) => {
        const was = line?.data;
        const now = noEmptyLists(who, child, line?.id !== undefined ? "update" : "create", was);
        return now === was ? line : { ...line, data: now };
      });
      return [[key, lines.some((line, i) => line !== v[i]) ? lines : v]];
    });
    return kept.length === all.length && kept.every(([, v], i) => v === all[i][1]) ? data : Object.fromEntries(kept);
  };
  // The last click write of this member: its answer, and when it ended (infinite while it runs).
  let last: { saved: Promise<boolean>; endedAt: number } | null = null;
  // STU-FILE Q6. One pick at a time, and at most `uploads_per_mount` for this frame.
  let picking = false;
  let picks = 0;
  // STU-FILE Q6 (verifier P2-2). One download at a time, and the live `blob:` URLs of the downloads.
  let downloading = false;
  const liveSaves: (() => void)[] = [];
  // STU-ART. Pictures have their own bucket and their own queue, so a grid of pictures never refuses a data read.
  // The queue holds one call for each name of the manifest key `assets` (at most 40).
  const assetTake = tokenBucket(ASSET_CALLS_PER_SECOND, now);
  const assetReads = readQueue(2, ASSET_NAMES_MAX);
  // STU-MAPS MAPS-1a D4. The lane of the map part: its own bucket, its own queue and its own count for the mount.
  const maps = opts.maps === true;
  const mapTake = tokenBucket(lim.map_calls_per_second, now);
  const mapQueue = readQueue(lim.map_calls_at_once, lim.map_calls_waiting);
  /** The times of the fetches of the window, oldest first (`map_fetches_per_window`). */
  const fetched: number[] = [];
  const takeFetch = (): boolean => {
    const t = now();
    while (fetched.length && fetched[0] <= t - lim.map_window_seconds * 1000) fetched.shift();
    if (fetched.length >= lim.map_fetches_per_window) return false;
    fetched.push(t);
    return true;
  };
  /**
   * One `maps.tile`. The request is checked before any fetch. A cached answer goes back at once. The BFF answer goes
   * back as `{status, bytes?, retryAfterMs?}`, so the kit reads 204, 404, 400 and 429 as a page reads them
   * (`fetchTransport`). Only a 200 goes into the cache of the page, so a 404 of a flag that is off never stays.
   */
  const mapTile = (args: unknown[], gone: AbortSignal): Promise<unknown> => {
    if (args.length !== 1) throw new BridgeCallError("door_refused", MAP_REQUEST_REASON);
    const request = mapRequestOf(args[0]);
    const cap = request.kind === "boundary" ? lim.map_boundary_bytes : lim.map_tile_bytes;
    const key = requestPath(request);
    const cache = opts.mapCache ?? pageMapCache();
    const hit = cache.get(key);
    if (hit) return Promise.resolve(new TransferAnswer({ status: 200, bytes: hit }, [hit]));
    // A hit fetches nothing, so only a fetch counts against the window of the frame.
    if (!takeFetch()) throw new BridgeCallError("runtime_busy");
    return mapQueue.run(async () => {
      let bytes: ArrayBuffer | null;
      try {
        bytes = await (opts.mapFetch ?? fetchTransport)(request, gone);
      } catch (err) {
        if (gone.aborted) throw gone.reason;
        if (err instanceof MapRequestError) {
          return err.retryAfterMs === undefined ? { status: err.status } : { status: err.status, retryAfterMs: err.retryAfterMs };
        }
        throw new BridgeCallError("door_refused", MAP_FETCH_REASON);
      }
      if (gone.aborted) throw gone.reason;
      if (bytes === null) return { status: 204 };
      if (!(bytes instanceof ArrayBuffer) || bytes.byteLength > cap) throw new BridgeCallError("limit_exceeded");
      cache.set(key, bytes);
      return new TransferAnswer({ status: 200, bytes }, [bytes]);
    }, gone);
  };
  // STU-MAPS MAPS-2 D6. The route lane: its own bucket, one route at a time with ONE waiting slot (fix round 1),
  // and a count for the mount.
  const mapsRoute = maps && opts.mapsRoute === true;
  const routeTake = tokenBucket(lim.route_calls_per_second, now);
  let routing = false;
  let routes = 0;
  /** The newest route request that waits for the running one. An older waiter gets {@link ROUTE_REPLACED_REASON}. */
  let routeWaiter: {
    request: RouteRequest;
    gone: AbortSignal;
    resolve: (value: unknown) => void;
    reject: (err: unknown) => void;
  } | null = null;
  /** Run one route on the door. When it ends, the waiter of the slot runs next. */
  const runRoute = async (request: RouteRequest, gone: AbortSignal): Promise<unknown> => {
    const ask = opts.door.route;
    if (!ask) throw new BridgeCallError("door_refused", NO_ROUTE_REASON);
    if (routes >= lim.routes_per_mount) throw new BridgeCallError("runtime_busy");
    routing = true;
    routes += 1;
    try {
      let result: unknown;
      try {
        result = await ask.call(opts.door, request);
      } catch (err) {
        throw doorRefusal(err);
      }
      if (gone.aborted) throw gone.reason;
      return result;
    } finally {
      routing = false;
      const next = routeWaiter;
      routeWaiter = null;
      if (next) runRoute(next.request, next.gone).then(next.resolve, next.reject);
    }
  };
  /**
   * One `maps.route`. The request is checked before any call, and only the two numbers of each point go on
   * (`routeRequestOf`). The door of the page answers it: the real door asks the BFF, and a preview door answers a
   * straight sample line. A refusal keeps the plain sentence of the gateway as its reason.
   *
   * Fix round 1: while a route runs, the newest request waits in the one slot and runs next. So two maps on one
   * screen, or a new profile or stop during a lookup, each get their answer. An older waiter gets the plain answer
   * {@link ROUTE_REPLACED_REASON}, never `runtime_busy`, and it spends nothing.
   */
  const mapRoute = (args: unknown[], gone: AbortSignal): Promise<unknown> => {
    const request = args.length === 1 ? routeRequestOf(args[0]) : null;
    if (!request) throw new BridgeCallError("door_refused", ROUTE_REQUEST_REASON);
    if (!opts.door.route) throw new BridgeCallError("door_refused", NO_ROUTE_REASON);
    if (!routing) return runRoute(request, gone);
    if (routes >= lim.routes_per_mount) throw new BridgeCallError("runtime_busy");
    routeWaiter?.reject(new BridgeCallError("door_refused", ROUTE_REPLACED_REASON));
    return new Promise((resolve, reject) => {
      const entry = { request, gone, resolve, reject };
      routeWaiter = entry;
      gone.addEventListener("abort", () => {
        if (routeWaiter === entry) routeWaiter = null;
        reject(gone.reason);
      }, { once: true });
    });
  };
  // STU-MAPS MAPS-3b D3 (task 6452). The place lane: its own bucket and its own count for the mount.
  const mapsPlace = maps && opts.mapsPlace === true;
  const placeTake = tokenBucket(lim.place_calls_per_second, now);
  let placed = 0;
  /**
   * One `maps.place`. The request is checked before any call, and only the text `q` goes on (`placeRequestOf`). The door
   * of the page answers it: the real door asks the BFF, and a preview door answers one sample place. A refusal keeps its
   * plain sentence as its reason. ⚠️ No reason and no log line holds the text.
   */
  const mapPlace = async (args: unknown[], gone: AbortSignal): Promise<unknown> => {
    const request = args.length === 1 ? placeRequestOf(args[0]) : null;
    if (!request) throw new BridgeCallError("door_refused", PLACE_REQUEST_REASON);
    const ask = opts.door.place;
    if (!ask) throw new BridgeCallError("door_refused", NO_PLACE_REASON);
    if (placed >= lim.places_per_mount) throw new BridgeCallError("runtime_busy");
    placed += 1;
    let answer: unknown;
    try {
      answer = await ask.call(opts.door, request);
    } catch (err) {
      throw doorRefusal(err);
    }
    if (gone.aborted) throw gone.reason;
    return answer;
  };
  const methods: Readonly<Record<string, (args: unknown[], gone: AbortSignal) => Promise<unknown>>> = {
    // STU-MAPS MAPS-1a D2. The frame names a credit, never a URL. The parent opens the fixed `href` of that credit
    // at once, with no wait before it, so the activation of the click in the frame still holds.
    ...(maps
      ? {
          "maps.openCredit": async (args: unknown[]) => {
            const name = args[0];
            const credit = args.length === 1 && typeof name === "string" ? MAP_CREDITS.find((c) => c.name === name) : undefined;
            if (!credit) throw new BridgeCallError("door_refused", CREDIT_REASON);
            if (!(opts.activation ?? hasActivation)()) throw new BridgeCallError("door_refused", CREDIT_CLICK_REASON);
            (opts.openUrl ?? openNoOpener)(credit.href);
            return true;
          },
        }
      : {}),
    "door.read": (args, gone) => {
      const source = readSource(args[0]);
      // SHARE-1f-2: what is hidden now is not in this answer.
      viewer();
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
      const { action, args: given } = runArgs(args);
      let body = given;
      const unknown = opts.door.vet?.(action);
      if (unknown) throw new BridgeCallError("door_refused", unknown);
      const ask = opts.ask;
      if (!ask) throw new BridgeCallError("door_refused", NO_ASK_REASON);
      // BRAIN-8c: `can` speaks of the records of the app. A core write takes the card for each member, and the CRM or
      // Projects decides with the access of that member.
      const seen = viewer();
      const who = isCoreWrite(action) ? null : seen;
      const write = who ? OBJECT_WRITE.exec(action) : null;
      if (who && !(write && mayWrite(who, write[1], write[2] as WriteVerb))) throw new BridgeCallError("door_refused", readOnlyWords(who, write?.[1]));
      if (who && write) {
        // The door wraps a bare row in `data` later (`writeBody`), so the guard reads the wrapped one too.
        let sent: Record<string, unknown>;
        try {
          sent = writeBody(action, body);
        } catch {
          throw new BridgeCallError("door_refused", BYTES_REASON);
        }
        const data = noEmptyLists(who, write[1], write[2], sent.data);
        if (data !== sent.data) body = sent = { ...sent, data };
        const no = shutKey(who, write[1], write[2], sent.data);
        if (no) throw no;
      }
      if (asking) throw new BridgeCallError("runtime_busy");
      // STU-L1e D4. Read at once, before any wait: the gate asks the activation of the parent now.
      const clicked = gate !== null && isClickAction(action) && clicks < lim.click_writes_per_mount && gate.take();
      if (clicked) clicks += 1;
      else if (who) {
        if (gate === null || !isClickAction(action)) throw new BridgeCallError("door_refused", write?.[2] === "delete" ? NO_DELETE_REASON : NO_CARD_REASON);
        if (clicks >= lim.click_writes_per_mount) throw new BridgeCallError("runtime_busy");
        // One press gives one write. A screen that sends two after one press gets the truth about the first one.
        const near = last !== null && now() - last.endedAt < CLICK_SPAN_MS;
        throw new BridgeCallError("door_refused", near && await last!.saved ? SECOND_WRITE_REASON : PRESS_AGAIN_REASON);
      } else if (asks >= lim.asks_per_mount) throw new BridgeCallError("runtime_busy");
      else {
        asking = true;
        asks += 1;
      }
      let done: (saved: boolean) => void = () => undefined;
      const mine = { saved: new Promise<boolean>((r) => { done = r; }), endedAt: Infinity };
      if (who) last = mine;
      try {
        const out = await ask(action, body, gone, clicked || undefined);
        done((out as { ok?: unknown } | null)?.ok === true);
        if (gone.aborted) throw gone.reason;
        if (jsonBytes(out) > lim.output_bytes) throw new BridgeCallError("limit_exceeded");
        return out;
      } catch (err) {
        throw who ? plainRefusal(err, who) : err;
      } finally {
        done(false);
        mine.endedAt = now();
        if (!clicked) {
          asking = false;
          // STU-L1e D3: a click on Approve or Decline of the card is not a Save.
          gate?.stamp();
        }
      }
    },
    // Task 6459. The two counts of this frame live here only, so a screen asks for them and never counts for itself.
    // A click write needs a click write left, and each other write needs a card left.
    // SHARE-1f-2: a member who does not own the app has a card for a core write only (`cards`, BRAIN-8c), and has a click
    // write only with a role that writes.
    "door.changes": async (): Promise<PageChanges> => {
      const who = viewer();
      const cards = who && !who.cards ? 0 : Math.max(0, lim.asks_per_mount - asks);
      const saves = clickWrites && (!who || Object.keys(who.can ?? {}).some((o) => mayWrite(who, o, "create") || mayWrite(who, o, "update")));
      return { left: cards + (saves ? Math.max(0, lim.click_writes_per_mount - clicks) : 0), card: asking };
    },
    // STU-FILE Q6. The rate passed in `run`. The args come next, then the picker opens with NO wait before
    // it, so the activation of the click in the frame still holds. Then the size, the accept, the thumbnail
    // and the upload. A door with no `upload` (the preview) sends no byte and answers `id: null`.
    "door.pickFile": (args, gone) => {
      let req: PickRequest;
      try {
        req = pickRequest(args[0]);
      } catch (err) {
        throw new BridgeCallError("door_refused", err instanceof Error ? err.message : undefined);
      }
      const picker = opts.picker;
      if (!picker) throw new BridgeCallError("door_refused", NO_PICKER_REASON);
      // SHARE-1f-2: no file window opens for a member whose roles do not write the object.
      const who = viewer();
      if (who && !mayWrite(who, req.object, "create") && !mayWrite(who, req.object, "update")) {
        throw new BridgeCallError("door_refused", readOnlyWords(who, req.object));
      }
      if (who && !maySet(who, req.object, req.field)) throw new BridgeCallError("door_refused", closedKeyReason(req.field));
      if (picking || picks >= lim.uploads_per_mount) throw new BridgeCallError("runtime_busy");
      picking = true;
      picks += 1;
      let opened: Promise<File | null>;
      try {
        opened = picker.pick(req, gone);
      } catch (err) {
        picking = false;
        throw err;
      }
      return (async (): Promise<TransferAnswer | null> => {
        try {
          const file = await opened;
          if (gone.aborted) throw gone.reason;
          if (!file) return null;
          if (file.size > lim.upload_bytes) throw new BridgeCallError("limit_exceeded");
          if (req.accept && !acceptsFile(file, req.accept)) throw new BridgeCallError("door_refused", ACCEPT_REASON);
          const preview = await (opts.thumbnail ?? makeThumbnail)(file).catch(() => null);
          if (gone.aborted) throw gone.reason;
          const moves = preview ? [preview] : [];
          const upload = opts.door.upload;
          if (!upload) {
            const local: PickedFile = { id: null, name: file.name, mime: file.type || "application/octet-stream", size: file.size, preview };
            return new TransferAnswer(local, moves);
          }
          let up: UploadedFile;
          try {
            up = await upload.call(opts.door, req.object, req.field, file);
          } catch (err) {
            throw who ? plainRefusal(doorRefusal(err), who) : doorRefusal(err);
          }
          if (gone.aborted) throw gone.reason;
          const saved: PickedFile = { id: up.id, name: up.name, mime: up.mime, size: up.size, preview };
          return new TransferAnswer(saved, moves);
        } finally {
          picking = false;
        }
      })();
    },
    // STU-FILE Q6. The bytes of one file, in a slot of the read queue, moved to the frame.
    "door.file": (args, gone) => {
      const ref = refOf(args[0]);
      // A host with no picker has no file method (STUDIO_FILE_UPLOAD_ORGS, review P3-2).
      const read = opts.picker ? opts.door.file : undefined;
      if (!read) throw new BridgeCallError("door_refused", NO_FILE_REASON);
      return reads.run(async () => {
        let got: FileBytes;
        try {
          got = await read.call(opts.door, ref);
        } catch (err) {
          throw doorRefusal(err);
        }
        if (gone.aborted) throw gone.reason;
        if (!(got.bytes instanceof ArrayBuffer) || got.bytes.byteLength > lim.file_bytes) throw new BridgeCallError("limit_exceeded");
        return new TransferAnswer({ name: got.name, mime: got.mime, size: got.bytes.byteLength, bytes: got.bytes }, [got.bytes]);
      }, gone);
    },
    // STU-ART: one graphic of the app, in a slot of the picture queue. A host with no asset read gives null.
    "door.asset": async (args, gone) => {
      const name = args[0];
      if (typeof name !== "string" || !ASSET_NAME.test(name)) return null;
      const read = opts.door.asset;
      if (!read) return null;
      return assetReads.run(async () => {
        let got: AssetBytes | null;
        try {
          got = await read.call(opts.door, name);
        } catch (err) {
          throw doorRefusal(err);
        }
        if (gone.aborted) throw gone.reason;
        if (!got) return null;
        if (!(got.bytes instanceof ArrayBuffer) || got.bytes.byteLength > lim.file_bytes) throw new BridgeCallError("limit_exceeded");
        return new TransferAnswer({ mime: got.mime, bytes: got.bytes }, [got.bytes]);
      }, gone);
    },
    // STU-FILE Q6. The parent reads the file through the same checks as `door.file`, then saves it with a
    // hidden link of its own. The frame gets `true`, and no byte. A download needs the activation of a click in
    // the frame, and one runs at a time, so a screen cannot fill the disk of the member.
    "door.download": (args, gone) => {
      const ref = refOf(args[0]);
      if (!opts.picker) throw new BridgeCallError("door_refused", NO_FILE_REASON);
      if (!(opts.activation ?? hasActivation)()) throw new BridgeCallError("door_refused", DOWNLOAD_CLICK_REASON);
      const read = opts.door.file;
      if (!read) throw new BridgeCallError("door_refused", NO_FILE_REASON);
      if (downloading) throw new BridgeCallError("runtime_busy");
      downloading = true;
      return reads.run(async () => {
        let got: FileBytes;
        try {
          got = await read.call(opts.door, ref);
        } catch (err) {
          throw doorRefusal(err);
        }
        if (gone.aborted) throw gone.reason;
        if (!(got.bytes instanceof ArrayBuffer) || got.bytes.byteLength > lim.file_bytes) throw new BridgeCallError("limit_exceeded");
        const free = (opts.save ?? saveBytes)(got);
        if (typeof free === "function") {
          liveSaves.push(free);
          while (liveSaves.length > LIVE_DOWNLOADS) (liveSaves.shift() as () => void)();
        }
        return true;
      }, gone).finally(() => {
        downloading = false;
      });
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
    if (disposed) throw new BridgeCallError("runtime_busy");
    // STU-MAPS MAPS-1a D4: the map lane branches here, BEFORE the take of the shared bucket, so a map never takes from
    // the 20 calls a second of the door. It takes from its own bucket of 60.
    const lane = maps && call.method === "maps.tile";
    // STU-MAPS MAPS-2 D6: the route lane branches here too, and takes from its own small bucket.
    const routeLane = mapsRoute && call.method === "maps.route";
    // STU-MAPS MAPS-3b D3: the place lane too. It does not need the route fact.
    const placeLane = mapsPlace && call.method === "maps.place";
    const method = lane ? mapTile : routeLane ? mapRoute : placeLane ? mapPlace : Object.hasOwn(methods, call.method) ? methods[call.method] : undefined;
    if (!method) throw new BridgeCallError("door_refused", "A screen has no such method.");
    if (!(lane ? mapTake() : routeLane ? routeTake() : placeLane ? placeTake() : call.method === "door.asset" ? assetTake() : take())) throw new BridgeCallError("runtime_busy");
    // STU-FILE Q6: no call carries bytes from the frame. A file goes up through `door.pickFile` only. A host with
    // no picker has no file method (STUDIO_FILE_UPLOAD_ORGS), so there the call goes on as before.
    // The size comes first (review P3-3), so a call over the cap costs no walk of its arguments.
    if (jsonBytes(call.args, lim.input_bytes) > lim.input_bytes) throw new BridgeCallError("limit_exceeded");
    if (opts.picker && holdsBytes(call.args)) throw new BridgeCallError("door_refused", BYTES_REASON);
    const gone = new AbortController();
    live.add(gone);
    let timer: ReturnType<typeof setTimeout> | undefined;
    // STU-L1c D5 (audit H3): a `door.run` waits for the member, so it has its own limit.
    // STU-FILE Q6: a pick waits for the member and the upload, so it has its own limit too.
    // STU-MAPS MAPS-2 D6 (fix round 1): a route may wait for the running one, so it has a limit of its own too.
    const seconds = call.method === "door.run" ? runSeconds(lim) : call.method === "door.pickFile" ? lim.pick_seconds
      : call.method === "maps.route" ? lim.route_seconds : lim.call_seconds;
    const late = new Promise<never>((_, reject) => {
      timer = setTimeout(() => {
        const err = new BridgeCallError("timeout");
        gone.abort(err);
        reject(err);
      }, seconds * 1000);
    });
    try {
      return await Promise.race([method(call.args, gone.signal), late]);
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
      mapQueue.dispose();
      assetReads.dispose();
      for (const free of liveSaves.splice(0)) free();
    },
    stats: () => ({ ...reads.size(), disposed }),
  });
}

/**
 * The error part of a reply. A {@link BridgeCallError} carries its code, its
 * sentence and the reason of the door. Each other error keeps the plain message
 * that the App Runtime SDK has always read.
 */
export function bridgeErrorReply(err: unknown): { error: string; code?: StudioCodeError; reason?: string } {
  if (err instanceof BridgeCallError) {
    return { error: err.message, code: err.code, ...(err.reason ? { reason: err.reason } : {}) };
  }
  return { error: err instanceof Error ? err.message : String(err) };
}

interface CcSdkRequest {
  __ccsdk: true;
  id: string;
  method: string;
  args: unknown[];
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

/** Each SDK posts this every `BEAT_EVERY_MS`: its document still runs (L1b D6, task 5805). */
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

/**
 * Read an app-supplied path segment (table, key or tool), rejecting non-strings.
 *
 * Task 5780: "." and ".." are refused too. `encodeURIComponent` keeps dots,
 * and the browser removes those two dot segments of a path before it sends.
 * So `..` would climb out of `/api/apps/<slug>/data/` and reach another route
 * with the member's cookie. "..." is not a dot segment, and a stored key may
 * hold it, so it stays.
 */
export function seg(v: unknown, what: string): string {
  if (typeof v !== "string" || v.length === 0 || v.length > 200 || /^\.{1,2}$/.test(v)) {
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
      const tool = a0 as string;
      const toolPart = seg(a0, "tool");
      const args = (a1 ?? {}) as Record<string, unknown>;
      const url = `${base}/tools/${toolPart}`;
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
    const reply = (payload: { result?: unknown; error?: string; code?: string; reason?: string }, transfer?: Transferable[]) => {
      try {
        // STU-FILE Q6: the buffers of a file answer move to the frame, so the parent keeps no copy.
        if (transfer && transfer.length) (source as Window).postMessage({ __ccsdk: true, id: data.id, ...payload }, "*", transfer);
        else (source as Window).postMessage({ __ccsdk: true, id: data.id, ...payload }, "*");
      } catch {
        // Frame may have been torn down — nothing to do.
      }
    };

    const run = cur.dispatcher
      ? cur.dispatcher({ method: data.method, args: data.args })
      : dispatch(slug, data, cur.onToolConfirm);
    // Answer only while that window is still the live frame of the page.
    const stillOurs = () => !disposed && (getFrame()?.contentWindow ?? null) === source;
    run
      .then((result) => {
        if (!stillOurs()) return;
        if (result instanceof TransferAnswer) reply({ result: result.value ?? null }, result.transfer);
        else reply({ result: result ?? null });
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

// ─── The app frame of a page (task 4899) ──────────────────────────────────

/**
 * The gate of the app frame of one page, without React, so a node test can drive
 * it. A page writes a new nonce into each document that it shows. The gate knows
 * the nonce of the document on the page now (`show`). A listener of an older
 * nonce then gets no frame, so the `left` event that an old frame posts when React
 * removes it never kills the new frame. The count of the `load` events, the
 * `left` event and the beat come from {@link createFrameWatch}, as for a custom
 * screen. A frame with no `beat` for `BEAT_LIMIT_MS` dies (task 5805).
 */
export interface AppFrameGate {
  /** The page shows the document of `nonce` now, or none. */
  show(nonce: string | null): void;
  /** The nonce of the document on the page now. */
  live(): string | null;
  /** `frame` for the listener of `nonce`. Null when it is dead, or when the page shows another document. */
  frame(nonce: string, frame: HTMLIFrameElement | null): HTMLIFrameElement | null;
  /** Count one `load`. True only at the moment the frame dies (the second load). */
  load(frame: HTMLIFrameElement): boolean;
  /** The frame said that its document goes. True only at the moment the frame dies. */
  left(frame: HTMLIFrameElement): boolean;
  /** The SDK of `frame` posted `beat` at `now` (task 5805). */
  beat(frame: HTMLIFrameElement, now: number): void;
  /**
   * The check of each `BEAT_CHECK_MS` (task 5805). The clock of `frame` starts at its
   * first check. While the tab is `hidden`, the browser slows the timers, so the
   * clock starts again and nothing dies. True only at the moment the frame dies.
   */
  check(frame: HTMLIFrameElement, now: number, hidden: boolean): boolean;
}

export function createAppFrameGate(watch: FrameWatch = createFrameWatch()): AppFrameGate {
  let shown: string | null = null;
  return {
    show: (nonce) => {
      shown = nonce;
    },
    live: () => shown,
    frame: (nonce, frame) => (frame && nonce && shown === nonce && !watch.isDead(frame) ? frame : null),
    load: (frame) => watch.load(frame),
    left: (frame) => watch.left(frame),
    beat: (frame, now) => watch.beat(frame, now),
    check: (frame, now, hidden) => {
      watch.mount(frame, now);
      if (!hidden) return watch.stale(frame, now);
      watch.rest(frame, now);
      return false;
    },
  };
}

/** What {@link useAppFrame} gives the page. */
export interface AppFrame {
  /** The document of the frame, or null with no bundle. Use it as the `key` of the frame too. */
  srcDoc: string | null;
  /** Pass to `<SandboxedHtml iframeRef>`. */
  frameRef: RefObject<HTMLIFrameElement | null>;
  /** Pass to `<SandboxedHtml onFrameLoad>`. */
  onFrameLoad: (frame: HTMLIFrameElement) => void;
  /** True when the frame left its document. The page then unmounts it and offers {@link AppFrame.reload}. */
  left: boolean;
  /** Load the app again, in a new frame with a new nonce. */
  reload: () => void;
}

/**
 * The app frame of a page of the App Workshop, with its bridge (task 4899). It
 * builds the document with a new nonce for each bundle, installs
 * {@link useCcBridge}, and marks the frame dead at its second `load`, at its
 * `left` event, or when no `beat` comes for `BEAT_LIMIT_MS` (task 5805). A dead
 * frame gets no answer. The page must render the frame with
 * `key={srcDoc}`, so each document gets a new `<iframe>` and a new count.
 *
 * `remountKey`: change it when the page moves the frame to another place in the
 * tree. React then makes a new `<iframe>`, so the frame needs a new nonce too.
 *
 * Task 6475: the shell moves the page with `moveBefore`, which keeps the frame
 * (`lib/shell/pageHost.ts`). A browser with no `moveBefore` reloads the frame on
 * the move, and the shell first sends `PAGE_HOST_MOVE`. The hook then marks the
 * moved frame, makes a new document with a new nonce, and ignores the `load`,
 * `left` and beat of the moved frame. The page draws a fresh frame, not "This
 * app left its page". A late `left` of the moved frame names the old nonce,
 * which the bridge refuses. `CustomScreen` does the same (task 5566).
 */
export function useAppFrame(
  slug: string,
  bundle: string | null,
  opts: {
    mode: "draft" | "live";
    remountKey?: string;
    onConsoleEvent?: (e: CcConsoleEvent) => void;
    onToolConfirm?: (req: CcToolConfirmRequest) => Promise<CcToolConfirmDecision>;
  },
): AppFrame {
  const { mode } = opts;
  const remountKey = opts.remountKey ?? "";
  const [reloads, setReloads] = useState(0);
  // Task 6475: each plain move of the page host that reloaded the frame.
  const [moves, setMoves] = useState(0);
  const doc = useMemo(() => {
    if (!bundle) return null;
    // A new nonce for each document: a new bundle, a reload or a move of the frame.
    void reloads;
    void remountKey;
    void moves;
    const nonce = newBridgeNonce();
    return { nonce, srcDoc: buildAppSrcDoc(bundle, { slug, mode, nonce }) };
  }, [bundle, slug, mode, reloads, remountKey, moves]);
  const nonce = doc?.nonce ?? "";
  const frameRef = useRef<HTMLIFrameElement | null>(null);
  const [gate] = useState(() => createAppFrameGate());
  const [deadNonce, setDeadNonce] = useState<string | null>(null);
  // Task 6475: the frame that the shell moved with a plain move. Its events are the move, not an escape.
  const movedRef = useRef<HTMLIFrameElement | null>(null);
  // A layout effect: the gate knows the new document before any message of the old frame is read.
  useLayoutEffect(() => {
    gate.show(nonce || null);
  }, [gate, nonce]);
  useEffect(() => {
    const onMove = (e: Event) => {
      const frame = frameRef.current;
      const host = (e as CustomEvent<PageHostMoveDetail>).detail?.host;
      if (!frame || !host || !host.contains(frame) || !gate.frame(gate.live() ?? "", frame)) return;
      movedRef.current = frame;
      setMoves((n) => n + 1);
    };
    window.addEventListener(PAGE_HOST_MOVE, onMove);
    return () => window.removeEventListener(PAGE_HOST_MOVE, onMove);
  }, [gate]);
  const getFrame = useCallback(() => {
    const frame = frameRef.current;
    return frame === movedRef.current ? null : gate.frame(nonce, frame);
  }, [gate, nonce]);
  const onFrameLoad = useCallback(
    (frame: HTMLIFrameElement) => {
      if (frame === movedRef.current) return;
      if (gate.load(frame)) setDeadNonce(gate.live());
    },
    [gate],
  );
  const onFrameLeft = useCallback(() => {
    const frame = frameRef.current;
    if (frame && frame !== movedRef.current && gate.left(frame)) setDeadNonce(gate.live());
  }, [gate]);
  const onFrameBeat = useCallback(() => {
    const frame = frameRef.current;
    if (frame && frame !== movedRef.current) gate.beat(frame, Date.now());
  }, [gate]);
  // Task 5805: a frame that stops its beat dies. The clock starts at the mount, so
  // a frame that moves before its first load still goes.
  const liveNonce = nonce && deadNonce !== nonce ? nonce : null;
  useEffect(() => {
    if (!liveNonce) return;
    const tick = () => {
      const frame = frameRef.current;
      if (!frame || frame === movedRef.current || gate.live() !== liveNonce) return;
      const hidden = typeof document !== "undefined" && document.hidden;
      if (gate.check(frame, Date.now(), hidden)) setDeadNonce(liveNonce);
    };
    tick();
    const timer = setInterval(tick, BEAT_CHECK_MS);
    return () => clearInterval(timer);
  }, [gate, liveNonce]);
  useCcBridge(slug, {
    mode,
    nonce,
    getFrame,
    onFrameLeft,
    onFrameBeat,
    onConsoleEvent: opts.onConsoleEvent,
    onToolConfirm: opts.onToolConfirm,
  });
  const reload = useCallback(() => setReloads((n) => n + 1), []);
  return { srcDoc: doc?.srcDoc ?? null, frameRef, onFrameLoad, left: !!doc && deadNonce === doc.nonce, reload };
}
