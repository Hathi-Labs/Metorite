/**
 * The runtime of the frame of a custom screen (L1a D3, task 4785).
 *
 * The build step (`scripts/build-screen-runtime.mjs`, through `frameBuild.ts`)
 * bundles this file into one IIFE: React 19.2.4, `react-dom/client`,
 * `@cc/ui/blocks`, the `next/link` shim and the icon shim. The parent reads it
 * from its own origin and puts its text in the srcdoc, because the frame has no
 * network. It runs before the bundle of the screen (`frameMarkup`), and it sets
 * one global, `__ccScreen`:
 *
 *  - `modules`: the four imports that a screen may name. The compile of a screen
 *    (`screenCompile.ts`) turns each import into a read of this table;
 *  - `mount(Screen)`: the bundle calls it with its default export. The screen
 *    draws in `#root`, inside an error boundary, with a door over `window.cc`.
 *
 * The door of the frame reads through `cc.door.read`, so each read goes through
 * the broker of the parent, as the viewer (D4). STU-L1c D2: `run` goes through
 * `cc.door.run`. The parent asks the member on a card, and the frame gets the
 * answer of the write after Approve, or a refusal. The frame never writes direct.
 * STU-FILE Q6 (task 5775): `pickFile`, `file` and `download` go through `cc.door` too. The parent opens the
 * picker and uploads the file, so no byte goes from the frame to the parent. A `run` whose args hold a
 * `Blob`, a `File` or an `ArrayBuffer` is refused here, before any post, and the frame logs the reason
 * with `console.error`, so the render check of a draft fails that screen.
 * This file runs only in the frame. No page of the app imports it.
 * Fence: `frameRuntime.test.ts` and `e2e/studio-custom-screen.spec.ts`.
 */
import * as React from "react";
import { Component, createElement, type ComponentType, type ErrorInfo, type ReactNode } from "react";
import * as jsxRuntime from "react/jsx-runtime";
import * as ReactDOM from "react-dom";
import * as ReactDOMClient from "react-dom/client";

import * as blocks from "@cc/ui/blocks";
import { ToastProvider } from "@/components/ui/Toast";
import { rootPainted } from "@/lib/studio/rootPainted";
import { runLayoutLint } from "@/lib/studio/layoutLint";
import { runViewWalk } from "@/lib/studio/viewWalk";
import { somethingDrawn } from "@/lib/studio/drawnFact";
import { codeFirstFrame } from "@/lib/studio/frameFact";
import { installFrameSubmit } from "@/lib/studio/frameSubmit";
import type { ActionResult, AssetBytes, PageChanges, Row, StudioDataDoor, StudioSource } from "@/lib/studio/dataDoor";
import { BYTES_REASON, holdsBytes } from "@/lib/studio/outsideKit/writeBody";
import type { FileBytes, FileRef, PickRequest, PickedFile } from "@/lib/studio/fileRef";
import { UNKNOWN_ACTION } from "@/lib/studio/doorVet";
import { CHANGE_REFUSED_WORDS, UNSURE_SENTENCE, isMemberReason } from "@/lib/studio/screenMemberWords";
import { readResult } from "@/lib/studio/readResult";
import { useMe } from "@/lib/studio/screenMe";
import type { MapLane } from "@/lib/studio/kit/maps";

interface ScreenSdk {
  door: {
    read(source: StudioSource): Promise<unknown>;
    run(action: string, args?: Record<string, unknown>): Promise<unknown>;
    /** Task 6459. Old pages have none. */
    changes?(): Promise<unknown>;
    /** STU-FILE Q6. Old pages have none. */
    pickFile?(req: PickRequest): Promise<unknown>;
    asset?(name: string): Promise<unknown>;
    file?(ref: FileRef): Promise<unknown>;
    download?(ref: FileRef): Promise<unknown>;
  };
  /** STU-CF-R4: the member who views the screen, `{ email, name }`. Read it with `useMe()` of the kit. Old pages have none. */
  me?: { email: string; name: string };
  /** STU-MAPS (tasks 6250, 6252): the map lane, only for an org with maps on. `route` needs the routes too. */
  maps?: MapLane;
  /** Task 5761: true in the frame of the author check. The runtime opens each view once (`viewWalk.ts`). */
  walk?: boolean;
  /** STU-CF-R3: tell the page what the first paint held. Old pages have none. */
  rendered?: (painted: boolean, note?: string) => void;
}

/** Main's words of a refused change: the reason of the door, else the message of the SDK. */
function mainRefusedWords(err: unknown): string {
  const e = err as { reason?: unknown; message?: unknown } | null;
  if (e && typeof e.reason === "string" && e.reason) return e.reason;
  if (e && typeof e.message === "string" && e.message) return e.message;
  return "The change did not run.";
}

/** True once the screen threw while it drew. A beat of the walk must not turn that report back into a paint. */
let threw = false;

/** Tell the page that the first paint held something (`painted`), or nothing or a crash. Never throws. */
function reportRender(painted: boolean, note?: string): void {
  try {
    (window as unknown as { cc?: ScreenSdk }).cc?.rendered?.(painted, note);
  } catch {
    /* the report is best effort */
  }
}

/** How long after the first paint the layout lint measures. */
const LAYOUT_LINT_DELAY_MS = 800;

/** How long the beacon waits for an animation frame before it reports anyway. */
const BEACON_FALLBACK_MS = 500;

/**
 * After the first commit, one frame later: report whether `#root` holds a painted screen. A frame that the
 * browser does not draw (off screen, or in a hidden tab) gets no animation frame, so a timer reports too.
 * The first of the two reports, once. `rootPainted` reads the DOM only, so it needs no drawn frame.
 */
function RenderBeacon(): null {
  React.useEffect(() => {
    let done = false;
    let repeat: ReturnType<typeof setInterval> | undefined;
    // Task 6001: the report for the CHECK is as before: `rootPainted`, once. For the bar of the editor, a frame that was
    // empty says "drawn" when something is drawn later (a canvas, an image, an svg, an input, a coloured box, or text).
    // The note "drawn" never reaches the check (`CustomScreen`), so the rule of the check stays strict.
    const isPainted = () => {
      const root = document.getElementById("root");
      return !!root && rootPainted(root);
    };
    const later = () => {
      let tries = 0;
      const look = () => {
        const root = document.getElementById("root");
        if (!threw && root && (rootPainted(root) || somethingDrawn(root))) {
          clearInterval(repeat);
          reportRender(true, "drawn");
          return true;
        }
        return false;
      };
      if (look()) return;
      repeat = setInterval(() => {
        tries += 1;
        if (!look() && tries >= 120) clearInterval(repeat);
      }, 500);
    };
    const report = () => {
      if (done) return;
      done = true;
      const painted = isPainted();
      reportRender(painted, painted ? undefined : "The screen drew nothing.");
      if (!painted) later();
      // STU-CF-R3: a layout fault of the kit shapes is a console error, so the render check fails the draft.
      // It waits a little, so rows that came after the first commit are drawn too. The draft check settles 2.5 s.
      if (painted) setTimeout(() => runLayoutLint(), LAYOUT_LINT_DELAY_MS);
      // Task 5761: the author check then opens each tab and view. The first view has its lint above, so the walk waits for it.
      if (painted && (window as unknown as { cc?: ScreenSdk }).cc?.walk === true) setTimeout(() => void runViewWalk((n) => { if (!threw) reportRender(true, `walk ${n}`); }), LAYOUT_LINT_DELAY_MS + 200);
    };
    const id = requestAnimationFrame(report);
    const timer = setTimeout(report, BEACON_FALLBACK_MS);
    return () => {
      cancelAnimationFrame(id);
      clearTimeout(timer);
      clearInterval(repeat);
    };
  }, []);
  return null;
}

/** The words of a refused change, from the error of the SDK: a plain reason of the door, else the member words of its `message`. */
function refusedWords(err: unknown): string {
  const e = err as { reason?: unknown; message?: unknown } | null;
  if (e && isMemberReason(e.reason)) return e.reason.trim();
  if (e && typeof e.message === "string" && e.message.trim()) return e.message;
  return CHANGE_REFUSED_WORDS;
}

/**
 * STU-CF-R3. A refusal of an action that the app does not know (`doorVet.ts`) is a fault of the screen, not of the
 * member. The frame writes it with `console.error`, so the render check of the draft fails the screen.
 * Any other refusal stays quiet: a decline, a busy door and a read-only app are not faults of the code.
 */
function logUnknownAction(err: unknown): void {
  const reason = (err as { reason?: unknown } | null)?.reason;
  if (typeof reason === "string" && reason.startsWith(UNKNOWN_ACTION)) console.error(reason);
}

/** The answer of a spend, as an `ActionResult`. A screen reads `ok`, `message` and `data` only. */
function resultOf(answer: unknown): ActionResult {
  const a = answer && typeof answer === "object" ? (answer as Record<string, unknown>) : {};
  return {
    ok: a.ok === true,
    ...(typeof a.message === "string" ? { message: a.message } : {}),
    ...("data" in a ? { data: a.data } : {}),
  };
}

function sdk(): ScreenSdk {
  const cc = (window as unknown as { cc?: ScreenSdk }).cc;
  if (!cc || !cc.door) throw new Error("The screen has no bridge.");
  return cc;
}

/** STU-FILE Q6. The answer of a pick, as the frame reads it, or null for a cancel. */
function pickedOf(answer: unknown): PickedFile | null {
  if (!answer || typeof answer !== "object") return null;
  const a = answer as Record<string, unknown>;
  return {
    id: typeof a.id === "string" ? a.id : null,
    name: typeof a.name === "string" ? a.name : "",
    mime: typeof a.mime === "string" ? a.mime : "",
    size: typeof a.size === "number" ? a.size : 0,
    preview: a.preview instanceof ArrayBuffer ? a.preview : null,
  };
}

/** STU-FILE Q6. The answer of `door.file`, or a throw when it holds no bytes. */
function bytesOf(answer: unknown): FileBytes {
  const a = (answer && typeof answer === "object" ? answer : {}) as Record<string, unknown>;
  if (!(a.bytes instanceof ArrayBuffer)) throw new Error("The door gave no file.");
  return {
    name: typeof a.name === "string" ? a.name : "file",
    mime: typeof a.mime === "string" ? a.mime : "application/octet-stream",
    size: a.bytes.byteLength,
    bytes: a.bytes,
  };
}

/**
 * STU-FILE Q6. The file methods of the door, only when the SDK of the frame holds them: an org on
 * STUDIO_CODE_FIRST_ORGS and STUDIO_FILE_UPLOAD_ORGS. With none, `FileField` says that the page takes no file.
 */
function fileMethods(): Pick<StudioDataDoor, "pickFile" | "file" | "download"> {
  // A frame with no window is a test of the mount: no SDK, so no file method.
  const door = typeof window === "undefined" ? undefined : (window as unknown as { cc?: ScreenSdk }).cc?.door;
  if (!door || !door.pickFile || !door.file || !door.download) return {};
  const { pickFile, file, download } = door;
  return {
    pickFile: async (req: PickRequest): Promise<PickedFile | null> => pickedOf(await pickFile(req)),
    file: async (ref: FileRef): Promise<FileBytes> => bytesOf(await file(ref)),
    download: async (ref: FileRef): Promise<boolean> => (await download(ref)) === true,
  };
}

/** Task 6459. The changes that the page can still send, only when the SDK of the frame can ask for them. */
function changesMethod(): Pick<StudioDataDoor, "changes"> {
  const changes = typeof window === "undefined" ? undefined : (window as unknown as { cc?: ScreenSdk }).cc?.door?.changes;
  if (!changes) return {};
  return {
    changes: async (): Promise<PageChanges> => {
      const a = ((await changes()) ?? {}) as Record<string, unknown>;
      return { left: typeof a.left === "number" ? a.left : 0, card: a.card === true };
    },
  };
}

/** STU-ART. `door.asset`, only when the SDK of the frame holds it (an org on STUDIO_CODE_FIRST_ORGS and STUDIO_ART_ORGS). */
function assetMethod(): Pick<StudioDataDoor, "asset"> {
  const door = typeof window === "undefined" ? undefined : (window as unknown as { cc?: ScreenSdk }).cc?.door;
  const read = door?.asset;
  if (!read) return {};
  // One call for each name at a time: a list with the same picture on each row asks the parent once.
  const open = new Map<string, Promise<AssetBytes | null>>();
  const one = async (name: string): Promise<AssetBytes | null> => {
    const a = (await read(name)) as { mime?: unknown; bytes?: unknown } | null;
    if (!a || !(a.bytes instanceof ArrayBuffer)) return null;
    return { mime: typeof a.mime === "string" ? a.mime : "image/webp", bytes: a.bytes };
  };
  return {
    asset: (name: string): Promise<AssetBytes | null> => {
      let p = open.get(name);
      if (!p) {
        p = one(name).finally(() => open.delete(name));
        open.set(name, p);
      }
      return p;
    },
  };
}

/** The door of the frame: each read goes to the parent over the bridge. */
export function frameDoor(): StudioDataDoor {
  const on = codeFirstFrame();
  const files = fileMethods();
  return {
    scope: "screen:frame",
    // STU-CF-R4: the viewer. A screen that reads `door.me` gets what `useMe()` gives, and never a name that is made up.
    // Off the code-first fact the door has no `me`, as on main.
    ...(on ? { me: useMe() } : {}),
    async read(source: StudioSource): Promise<Row[]> {
      let rows: unknown;
      try {
        rows = await sdk().door.read(source);
      } catch (err) {
        if (on) logUnknownAction(err);
        throw err;
      }
      if (!Array.isArray(rows)) throw new Error("The door gave no rows.");
      // The rows also answer `ok`, `rows` and `records`, the shape a model often writes for a read (task 5554).
      // Off the code-first fact the rows are the array that the door gave, as on main.
      return on ? readResult(rows as Row[]) : (rows as Row[]);
    },
    async run(action: string, args?: Record<string, unknown>): Promise<ActionResult> {
      // STU-FILE Q6: a file never rides in a write. The screen code is at fault, so the frame logs it. A frame with
      // no file method keeps the run of before.
      if (files.pickFile && holdsBytes(args)) {
        console.error(BYTES_REASON);
        return { ok: false, message: BYTES_REASON };
      }
      try {
        return resultOf(await sdk().door.run(action, args));
      } catch (err) {
        if (on) logUnknownAction(err);
        const message = on ? refusedWords(err) : mainRefusedWords(err);
        // Task 6499: a lost answer is its own result, not a refusal.
        return on && (err as { reason?: unknown } | null)?.reason === UNSURE_SENTENCE ? { ok: false, unsure: true, message } : { ok: false, message };
      }
    },
    ...(on ? changesMethod() : {}),
    ...files,
    ...assetMethod(),
  };
}

interface BoundaryState {
  error: string | null;
}

/** A screen that throws while it draws shows the error state of the kit, not a blank frame. */
class ScreenBoundary extends Component<{ children: ReactNode }, BoundaryState> {
  state: BoundaryState = { error: null };
  static getDerivedStateFromError(err: unknown): BoundaryState {
    return { error: err instanceof Error ? err.message : String(err) };
  }
  componentDidCatch(err: unknown, info: ErrorInfo): void {
    console.error(err instanceof Error ? err : new Error(String(err)), info.componentStack ?? "");
    threw = true;
    reportRender(false, "The screen threw while it drew.");
  }
  render(): ReactNode {
    if (this.state.error === null) return this.props.children;
    return createElement(blocks.StudioBlockState, {
      shape: "tile",
      noun: "screen",
      loading: false,
      error: this.state.error,
      forbidden: false,
      rows: 0,
      filtersActive: false,
    });
  }
}

/** Draw the default export of a screen in `#root`, under the toast provider that `useToast` reads. */
function mount(Screen: ComponentType<{ door: StudioDataDoor }>): void {
  const el = document.getElementById("root");
  if (!el) throw new Error("The frame has no root.");
  if (typeof Screen !== "function" && (typeof Screen !== "object" || Screen === null)) {
    throw new Error("The screen file has no default export of a component.");
  }
  const screen = createElement(Screen, { door: frameDoor() });
  // Task 6604: the frame has no allow-forms, so the browser blocks a form submission before its submit event.
  // The shim sends the submit event itself, so a screen's own <form onSubmit> runs. The sandbox stays as it is.
  if (typeof window !== "undefined") installFrameSubmit(window);
  ReactDOMClient.createRoot(el).render(
    // STU-LAND (task 5554): the paint report and the layout lint are for a code-first org. Off, the tree is main's.
    codeFirstFrame()
      ? createElement(ScreenBoundary, null, createElement(ToastProvider, null, screen), createElement(RenderBeacon))
      : createElement(ScreenBoundary, null, createElement(ToastProvider, null, screen)),
  );
}

/**
 * The modules of the frame. The four imports of a screen, and `react-dom`, which the curated
 * libraries read (STU-CF-R1). A library file adds itself with `register`, once for each name.
 */
const modules: Record<string, unknown> = {
  react: React,
  "react/jsx-runtime": jsxRuntime,
  "react-dom": ReactDOM,
  "react-dom/client": ReactDOMClient,
  "@cc/ui/blocks": blocks,
};

/** A curated library file calls this to put its exports in `modules`. A name that is there stays. */
function register(spec: string, exports: unknown): void {
  if (Object.hasOwn(modules, spec)) throw new Error(`The frame already has the module ${spec}.`);
  modules[spec] = exports;
}

const runtime = Object.freeze({
  react: React.version,
  modules,
  register,
  mount,
});

(globalThis as unknown as { __ccScreen?: typeof runtime }).__ccScreen = runtime;
