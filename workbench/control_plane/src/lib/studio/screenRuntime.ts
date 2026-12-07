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
import type { ActionResult, Row, StudioDataDoor, StudioSource } from "@/lib/studio/dataDoor";

/** STU-CF-R3 A1. Who views the screen. No key holds an org id or a tenant id. */
interface ScreenViewer {
  name: string;
  email: string;
  role: string | null;
  org_name: string | null;
}

/** STU-CF-R3 A1. The query of `cc.data(object).list`. `cursor` is the `next` of the page before. */
interface ScreenListQuery {
  where?: { field: string; op: string; value?: unknown }[];
  order?: { field: string; dir?: "asc" | "desc" } | null;
  limit?: number;
  cursor?: string | null;
}

/** STU-CF-R3 A1. One page of a list. `next` is null on the last page. */
interface ScreenPage {
  rows: Record<string, unknown>[];
  total: number | null;
  atLeast: number | null;
  next: string | null;
}

/** STU-CF-R3 A1. The records of one object of the app. */
interface ScreenObject {
  list(query?: ScreenListQuery): Promise<ScreenPage>;
  get(id: string): Promise<Record<string, unknown> | null>;
}

/**
 * STU-CF-R3 B1. The answer of one core read: the JSON of the app, cut to 50 rows.
 * A list page holds at most 50 rows. The door sets `page_size` to 50 when a list sends more or none,
 * so count `page` in pages of 50. More pages exist while `page * 50 < result.total`. Send `page_size`
 * as a whole number: the door refuses other text. `truncated` only means that the door cut this
 * answer. For the calendar, ask for a shorter window.
 */
interface ScreenCoreAnswer {
  result: unknown;
  /** True only when the door cut this answer. It does not say that a list has more pages: read `result.total`. */
  truncated: boolean;
}

/** STU-CF-R3 B1. The reads of one kind of core record, as the viewer. */
interface ScreenCoreReader {
  list(args?: Record<string, unknown>): Promise<ScreenCoreAnswer>;
  get(id: string): Promise<ScreenCoreAnswer>;
}

interface ScreenSdk {
  door: {
    read(source: StudioSource): Promise<unknown>;
    run(action: string, args?: Record<string, unknown>): Promise<unknown>;
  };
  me(): Promise<ScreenViewer>;
  data(object: string): ScreenObject;
  records: {
    deals: ScreenCoreReader;
    companies: ScreenCoreReader;
    contacts: ScreenCoreReader;
    tasks: ScreenCoreReader;
    calendar: { list(args?: Record<string, unknown>): Promise<ScreenCoreAnswer> };
  };
}

/** The words of a refused change, from the error of the SDK: the reason of the door, or the code sentence. */
function refusedWords(err: unknown): string {
  const e = err as { reason?: unknown; message?: unknown } | null;
  if (e && typeof e.reason === "string" && e.reason) return e.reason;
  if (e && typeof e.message === "string" && e.message) return e.message;
  return "The change did not run.";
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
  return {
    scope: "screen:frame",
    async read(source: StudioSource): Promise<Row[]> {
      const rows = await sdk().door.read(source);
      if (!Array.isArray(rows)) throw new Error("The door gave no rows.");
      return rows as Row[];
    },
    async run(action: string, args?: Record<string, unknown>): Promise<ActionResult> {
      try {
        return resultOf(await sdk().door.run(action, args));
      } catch (err) {
        return { ok: false, message: refusedWords(err) };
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
    throw new Error("The file index.tsx has no default export of a component.");
  }
  const screen = createElement(Screen, { door: frameDoor() });
  ReactDOMClient.createRoot(el).render(
    createElement(ScreenBoundary, null, createElement(ToastProvider, null, screen)),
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
