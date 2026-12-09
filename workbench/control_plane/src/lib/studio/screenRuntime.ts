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
import type { ActionResult, Row, StudioDataDoor, StudioSource } from "@/lib/studio/dataDoor";
import { UNKNOWN_ACTION } from "@/lib/studio/doorVet";
import { CHANGE_REFUSED_WORDS, isMemberReason } from "@/lib/studio/screenMemberWords";
import { readResult } from "@/lib/studio/readResult";
import { useMe } from "@/lib/studio/screenMe";

interface ScreenSdk {
  door: {
    read(source: StudioSource): Promise<unknown>;
    run(action: string, args?: Record<string, unknown>): Promise<unknown>;
  };
  /** STU-CF-R4: the member who views the screen, `{ email, name }`. Read it with `useMe()` of the kit. Old pages have none. */
  me?: { email: string; name: string };
  /** Task 5761: true in the frame of the author check. The runtime opens each view once (`viewWalk.ts`). */
  walk?: boolean;
  /** STU-CF-R3: tell the page what the first paint held. Old pages have none. */
  rendered?: (painted: boolean, note?: string) => void;
}

/**
 * STU-LAND (task 5554). True when the parent built the SDK for an org on STUDIO_CODE_FIRST_ORGS: only that SDK holds
 * `cc.me`. Off, the runtime keeps main's contract: the rows as the door gave them, main's words of a refused change,
 * no `door.me`, no paint report and no layout lint.
 */
function codeFirstFrame(): boolean {
  try {
    const cc = (window as unknown as { cc?: object }).cc;
    return !!cc && Object.prototype.hasOwnProperty.call(cc, "me");
  } catch {
    return false;
  }
}

/** Main's words of a refused change: the reason of the door, else the message of the SDK. */
function mainRefusedWords(err: unknown): string {
  const e = err as { reason?: unknown; message?: unknown } | null;
  if (e && typeof e.reason === "string" && e.reason) return e.reason;
  if (e && typeof e.message === "string" && e.message) return e.message;
  return "The change did not run.";
}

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
    const report = () => {
      if (done) return;
      done = true;
      const root = document.getElementById("root");
      const painted = !!root && rootPainted(root);
      reportRender(painted, painted ? undefined : "The screen drew nothing.");
      // STU-CF-R3: a layout fault of the kit shapes is a console error, so the render check fails the draft.
      // It waits a little, so rows that came after the first commit are drawn too. The draft check settles 2.5 s.
      if (painted) setTimeout(() => runLayoutLint(), LAYOUT_LINT_DELAY_MS);
      // Task 5761: the author check then opens each tab and view. The first view has its lint above, so the walk waits for it.
      if (painted && (window as unknown as { cc?: ScreenSdk }).cc?.walk === true) setTimeout(() => void runViewWalk(() => reportRender(true)), LAYOUT_LINT_DELAY_MS + 200);
    };
    const id = requestAnimationFrame(report);
    const timer = setTimeout(report, BEACON_FALLBACK_MS);
    return () => {
      cancelAnimationFrame(id);
      clearTimeout(timer);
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

/** The door of the frame: each read goes to the parent over the bridge. */
export function frameDoor(): StudioDataDoor {
  const on = codeFirstFrame();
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
      try {
        return resultOf(await sdk().door.run(action, args));
      } catch (err) {
        if (on) logUnknownAction(err);
        return { ok: false, message: on ? refusedWords(err) : mainRefusedWords(err) };
      }
    },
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
