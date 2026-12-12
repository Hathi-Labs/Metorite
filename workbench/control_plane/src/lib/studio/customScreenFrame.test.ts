/**
 * The policy of the frame of a custom screen (`ai_studio.md` §19.10 rule 14,
 * L1a S2, S3 and S4, task 4785). Host functions are the only way out.
 *
 *  - The frame is the one frame of `SandboxedHtml`: `sandbox="allow-scripts"` and
 *    no other token, `allow=""`, and no new srcdoc sink (`htmlSinks.test.ts`).
 *  - Its CSP is `FRAME_CSP`, with `connect-src 'none'`.
 *  - No token, cookie or session value goes into the srcdoc. The only member text
 *    in it is the compiled code, as JSON, beside the kit CSS and the icon map.
 *  - `CustomScreen` brokers each call with `screenDispatcher`, never with the App
 *    Runtime methods, and it fills a cell: no rail, no bar, no bell, no palette.
 *
 * The browser half is `e2e/studio-custom-screen.spec.ts`. Mutations, each turns a
 * named case red:
 *   - add `allow-same-origin` to the frame of SandboxedHtml -> "allow-scripts and nothing else".
 *   - draw an `<iframe srcDoc>` in CustomScreen -> "draws through SandboxedHtml".
 *   - drop `dispatcher` from the useCcBridge call -> "brokers each call with the screen dispatcher".
 *   - put `document.cookie` into the SDK -> "holds no token, cookie or session value".
 *   - drop `onFrameLoad` or the `key` from the SandboxedHtml of CustomScreen -> "counts the loads of each frame".
 *   - drop the removeChild of the SDK script -> "each script of the frame leaves the DOM".
 *   - let getFrame return a dead frame -> "counts the loads of each frame".
 *   - drop `onFrameBeat` or the stale check from CustomScreen -> "kills a frame that stops its beat".
 *   - drop the `watch.mount` calls from CustomScreen -> "starts the clock at the mount".
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { buildScreenSdk } from "@/app/build/apps/lib/ccBridge";
import { FRAME_CSP, buildSrcDoc } from "@/lib/theme/sandbox-frame";
import { THEME } from "@/lib/theme/themes";

import { frameMarkup } from "./frameRuntime";

const SRC = path.resolve(__dirname, "../..");
const strip = (s: string) => s.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:"'`\\])\/\/[^\n]*/g, "$1");
const read = (rel: string) => strip(readFileSync(path.join(SRC, rel), "utf8"));
const SANDBOXED = read("components/SandboxedHtml.tsx");
const SCREEN = read("components/studio/CustomScreen.tsx");

/** A whole srcdoc of a screen, as `CustomScreen` and `SandboxedHtml` build it. */
function screenDoc(bundle: string, icons: Record<string, string> = {}): string {
  const html = buildScreenSdk({ slug: "fixture", nonce: "0123456789abcdef0123456789abcdef" }) + frameMarkup(["/* runtime */", bundle], ".bg-card{}");
  return buildSrcDoc(html, THEME, "dark", icons, "classic", "screen");
}

describe("the frame is the one sandboxed frame (S2)", () => {
  it("allow-scripts and nothing else, allow empty, no referrer", () => {
    const sandboxes = [...SANDBOXED.matchAll(/sandbox="([^"]*)"/g)].map((m) => m[1]);
    expect(sandboxes.length).toBeGreaterThanOrEqual(1);
    for (const s of sandboxes) expect(s).toBe("allow-scripts");
    expect((SANDBOXED.match(/<iframe\b/g) ?? []).length).toBe(sandboxes.length);
    expect((SANDBOXED.match(/\ballow=""/g) ?? []).length).toBe(sandboxes.length);
    expect((SANDBOXED.match(/referrerPolicy="no-referrer"/g) ?? []).length).toBe(sandboxes.length);
    for (const src of [SANDBOXED, SCREEN]) {
      expect(src).not.toMatch(/allow-same-origin|allow-popups|allow-top-navigation|allow-forms|allow-modals|allow-downloads/);
    }
  });

  it("draws through SandboxedHtml with the kind screen and the frame ref, and adds no frame of its own", () => {
    expect(SCREEN).toMatch(/<SandboxedHtml\b[^>]*\bkind="screen"/);
    expect(SCREEN).toMatch(/<SandboxedHtml\b[^>]*\biframeRef=\{frameRef\}/);
    expect(SCREEN).not.toMatch(/<iframe\b|srcDoc|srcdoc|dangerouslySetInnerHTML|innerHTML/);
    expect(SANDBOXED).toContain("buildSrcDoc(html, THEME, mode, icons, look, kind)");
  });

  it("the CSP of a screen is FRAME_CSP, with no network", () => {
    const doc = screenDoc("void 0;");
    const metas = [...doc.matchAll(/http-equiv="Content-Security-Policy" content="([^"]*)"/g)].map((m) => m[1]);
    expect(metas).toEqual([FRAME_CSP]);
    expect(FRAME_CSP).toContain("connect-src 'none'");
    // STU-FILE Q7 (task 5776): a thumbnail draws from a `blob:` URL of the frame. The frame still has no network.
    // Mutation (2026-12-09): drop `blob:` from FRAME_CSP and this line turns red.
    expect(FRAME_CSP).toContain("img-src data: blob:");
    expect(FRAME_CSP).not.toMatch(/img-src[^;]*(?:https?:|\*|'self')/);
    expect(FRAME_CSP).toContain("default-src 'none'");
    expect(FRAME_CSP).toContain("form-action 'none'");
    expect(FRAME_CSP).not.toMatch(/https?:|\*|'self'/);
  });
});

describe("no credential enters the frame (S3, S4)", () => {
  it("holds no token, cookie or session value", () => {
    const doc = screenDoc("window.__screen = 1;", { Zap: "<svg></svg>" });
    expect(doc).not.toMatch(/authorization|bearer|document\.cookie|set-cookie|localStorage|sessionStorage|indexedDB/i);
    expect(doc).not.toMatch(/session[_-]?(id|token)|next-auth|__Secure-|csrf/i);
    expect(doc).not.toMatch(/\/api\//);
  });

  it("the only member text is the compiled code, as JSON with no `<`", () => {
    const hostile = 'const s = "</script><script>parent.postMessage(1)</script><!--<script>";';
    const doc = screenDoc(hostile);
    expect(doc).not.toContain("</script><script>parent");
    const scripts = [...doc.matchAll(/<script>([\s\S]*?)<\/script>/g)].map((m) => m[1]);
    // The SDK, the mount of the code, and the bridge of the frame. Nothing else.
    expect(scripts).toHaveLength(3);
    expect(scripts[1]).toContain("new Function(s[i])");
    expect(scripts[1]).not.toContain("<");
    expect(scripts[2]).toContain("window.ccAction");
  });
});

describe("CustomScreen brokers through the one seam, and fills a cell", () => {
  it("brokers each call with the screen dispatcher, never the App Runtime methods", () => {
    expect(SCREEN).toMatch(/useCcBridge\(screenId, \{[^}]*\bdispatcher\b[^}]*\}\)/);
    // STU-LAND (task 5554): the door of the bridge is the door, or the door with no vet off the code-first fact.
    expect(SCREEN).toMatch(/screenDispatcher\(\{ door: bridgeDoor, navigate/);
    // STU-LAND (task 5554): the SDK follows the code-first fact of the job. Off, it is main's script.
    expect(SCREEN).toContain("buildScreenSdk({ slug: screenId, nonce, me: job.me, codeFirst: job.codeFirst, walk: job.walk, uploads: job.uploads })");
    expect(SCREEN).toContain("const css = job.codeFirst && result.css ? ");
    expect(SCREEN).toContain("icons: screenIconNames(files, job.codeFirst)");
    expect(SCREEN).not.toMatch(/buildAppSrcDoc|\/api\/apps|onToolConfirm/);
  });

  it("counts the loads of each frame, and marks a frame dead at the second (L1a fix round, P1-1)", () => {
    expect(SCREEN).toMatch(/<SandboxedHtml\b[^>]*\bkey=\{state\.html\}/);
    expect(SCREEN).toMatch(/<SandboxedHtml\b[^>]*\bonFrameLoad=\{onFrameLoad\}/);
    expect(SCREEN).toContain("createFrameWatch");
    // The bridge reads the frame through getFrame. A dead frame is no frame, so it gets no answer.
    expect(SCREEN).toMatch(/const getFrame = useCallback\(\(\) => \{[^}]*!watch\.isDead\(f\) \? f : null;/);
    expect(SCREEN).toMatch(/useCcBridge\(screenId, \{[^}]*\bonFrameLeft\b[^}]*\}\)/);
    expect(SCREEN).toContain('code: "frame_left"');
    expect(SANDBOXED).toContain("onLoad={(e) => onFrameLoad?.(e.currentTarget)}");
  });

  // Fix round, review P2: a frame that moves before its first load has a clock too.
  it("starts the clock at the mount, before the first load (L1b D6)", () => {
    expect(SCREEN).toContain("if (frameRef.current) watch.mount(frameRef.current, Date.now());");
    expect(SCREEN).toContain("const now = Date.now();\n      watch.mount(f, now);");
  });

  it("gives the frame a grace window when the tab shows again (STU-CF-R2)", () => {
    expect(SCREEN).toContain('document.addEventListener("visibilitychange", onVisible)');
    expect(SCREEN).toContain("watch.resume(f, Date.now())");
    expect(SCREEN).toContain('document.removeEventListener("visibilitychange", onVisible)');
  });

  it("kills a frame that stops its beat, and stops its queue (L1b D6)", () => {
    expect(SCREEN).toMatch(/useCcBridge\(screenId, \{[^}]*\bonFrameBeat\b[^}]*\}\)/);
    expect(SCREEN).toContain("watch.beat(f, Date.now())");
    // The check runs every BEAT_CHECK_MS. A stale frame stops the dispatcher and dies.
    expect(SCREEN).toMatch(/setInterval\(\(\) => \{[\s\S]*watch\.stale\(f, now\)\) \{\s*slot\.dispose\(\);\s*setDeadJob\(liveJob\);[\s\S]*\}, BEAT_CHECK_MS\)/);
    expect(SCREEN).toMatch(/document\.hidden\) \{\s*watch\.rest\(f, now\);/);
    // The SDK of the frame posts the beat: the frame doc holds the timer.
    expect(screenDoc("void 0;")).toMatch(/event: "beat"[\s\S]*every\(beat, 2000\)/);
  });

  it("each script of the frame leaves the DOM when it runs, so screen code never reads the nonce there", () => {
    const doc = screenDoc("void 0;");
    const scripts = [...doc.matchAll(/<script>([\s\S]*?)<\/script>/g)].map((m) => m[1]);
    // The SDK (it holds the nonce) and the mount of the code remove themselves. The bridge holds no secret.
    for (const sc of scripts.slice(0, 2)) expect(sc).toMatch(/currentScript[\s\S]*removeChild/);
    expect(scripts[0]).toContain("0123456789abcdef0123456789abcdef");
    expect(scripts[2]).not.toContain("0123456789abcdef0123456789abcdef");
  });

  // STU-L1c D4 and D6a (H4). Mutation: pass `onAsk` from the preview page -> this case fails.
  // Mutation: draw the card inside CustomScreen or its frame -> the second half fails.
  it("takes an optional ask handler, and only CodeScreenCell passes one (STU-L1c D6a)", () => {
    expect(SCREEN).toMatch(/const ask: ScreenAskHandler \| undefined = canAsk/);
    // STU-FILE Q6: the dispatcher also gets the picker of this block, over its own hidden input.
    // STU-L1e: the click writes of the org reach the dispatcher, never a test door.
    expect(SCREEN).toMatch(/screenDispatcher\(\{ door: bridgeDoor, navigate: \(href\) => navRef\.current\(href\), ask, picker, limits, clickWrites \}\)/);
    expect(SCREEN).toContain("const clickWrites = useStudioScreenClickWritesOn() && !isTestDoor(door);");
    expect(SCREEN).toMatch(/createFramePicker\(\{\s*input: \(\) => pickInput\.current,\s*open: openPicker,/);
    // Dark: the picker, its input and the file methods of the SDK are only for an org on both flags.
    // Mutation (2026-12-10): drop `codeFirst &&` or the `uploads ?` of the picker -> red.
    expect(SCREEN).toContain("const uploads = codeFirst && fileUpload && !isTestDoor(door);");
    expect(SCREEN).toMatch(/const picker = uploads\s*\? createFramePicker/);
    expect(SCREEN).toMatch(/\{uploads \? <input ref=\{pickInput\}/);
    expect(SCREEN).toContain("uploads: job.uploads })");
    expect(SCREEN).not.toMatch(/AppRequestCard|decideRequest|readRequest/);
    const preview = read("app/studio/screen-preview/page.tsx");
    expect(preview).toMatch(/<CustomScreen\b/);
    expect(preview).not.toMatch(/onAsk|useScreenAsk/);
    const cell = read("components/studio/CodeScreenCell.tsx");
    expect(cell).toMatch(/<CustomScreen [\s\S]*?onAsk=\{ask\.onAsk\} pickWords=\{pickWords\} \/>\s*\{ask\.card\}/);
    // The card is the one card, drawn by the parent beside the frame.
    const card = read("components/studio/ScreenAskCard.tsx");
    expect(card).toMatch(/<AppRequestCard key=/);
    expect(card).not.toMatch(/<iframe|SandboxedHtml|srcDoc/);
  });

  it("reads no network itself, and writes nothing to the device", () => {
    expect(SCREEN).not.toMatch(/\bfetch\(|XMLHttpRequest|WebSocket|localStorage|sessionStorage|indexedDB/);
  });

  it("draws no rail, no app bar, no bell, no palette and no assistant (§5.5 rule 7)", () => {
    expect(SCREEN).not.toMatch(/AppTopBar|RailRow|NotificationBell|ShellBell|CommandPalette|AgentChat|useMobileDrawer/);
  });
});
