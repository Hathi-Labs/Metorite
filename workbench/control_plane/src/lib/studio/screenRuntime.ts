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
 * answer of the write after Approve, or a refusal. `cc.door.run` never writes direct.
 * STU-CF-R3 A2: `cc.data(o)` writes direct after a click of the viewer (`ScreenObject`).
 * STU-CF-R3 B2: `cc.records` changes a deal, a company, a contact or a task in a click only.
 * STU-CF-R3 C: `cc.ai.complete` makes one model call as the viewer, in a click only.
 * STU-CF-R3 D: `cc.files.upload` puts one file into a file field of a record, in a click only.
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
import type { ActionResult, Row, StudioDataDoor, StudioSource } from "@/lib/studio/dataDoor";
import { UNKNOWN_ACTION } from "@/lib/studio/doorVet";
import { readResult } from "@/lib/studio/readResult";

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

/**
 * STU-CF-R3 A2. One write of a batch. `values` are the fields that the write sets. A null clears a
 * field of an update.
 */
type ScreenBatchOp =
  | { op: "create"; values: Record<string, unknown> }
  | { op: "update"; id: string; values: Record<string, unknown> }
  | { op: "remove"; id: string };

/**
 * STU-CF-R3 A2. The answer of one write. `direct` is true when the write ran at once after a click
 * of the viewer, and false when the viewer approved it on a card. `id` is the id of the record.
 */
interface ScreenWriteResult {
  ok: boolean;
  id: string | null;
  direct: boolean;
}

/** STU-CF-R3 A2. The answer of a batch: the object, the op and the id of each write, in order. */
interface ScreenBatchResult {
  ok: boolean;
  writes: { object: string; op: string; id: string | null }[];
}

/**
 * STU-CF-R3 A1 and A2. The records of one object of the app.
 * Call each write in a click handler of the viewer. In the 5 s after a click or a key of the viewer,
 * `create`, `update` and `remove` write at once. Else they show a card, and the viewer approves the
 * write. `batch` runs at most 50 writes, all or none, and only in a click: else it is refused. A
 * refusal of a batch names the `index` of the write that the door refused, and nothing is written.
 */
interface ScreenObject {
  list(query?: ScreenListQuery): Promise<ScreenPage>;
  get(id: string): Promise<Record<string, unknown> | null>;
  create(values: Record<string, unknown>): Promise<ScreenWriteResult>;
  update(id: string, values: Record<string, unknown>): Promise<ScreenWriteResult>;
  remove(id: string): Promise<ScreenWriteResult>;
  batch(ops: ScreenBatchOp[]): Promise<ScreenBatchResult>;
}

/**
 * STU-CF-R3 B1. The answer of one core read: the JSON of the app, cut to 50 rows.
 * A list page holds at most 50 rows. The door sets `page_size` to 50 when a list sends more or none.
 * More pages exist while `page * page_size < result.total`, where `page_size` is at most 50. Send
 * `page_size` as a whole number: the door refuses other text. `truncated` only means that the door cut this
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

/**
 * STU-CF-R3 B2. The answer of one core write: `record` is the record that the app gave back, and
 * `id` is its id. A refusal rejects with one fixed sentence in `reason`, and holds no data of the app.
 */
interface ScreenCoreWriteResult {
  ok: boolean;
  id: string | null;
  record: Record<string, unknown> | null;
}

/**
 * STU-CF-R3 B2. A kind of core record that the viewer can change. Call `update` in a click handler of
 * the viewer: in the 5 s after a click or a key of the viewer it runs at once, as the viewer. With no
 * click it is refused, because a change of company data has no card. `values` takes only the fields
 * that a screen may set (`SCREEN_WRITE_FIELDS` of the gateway). The door refuses an owner, an assignee
 * and a linked record. A value of null changes nothing.
 */
interface ScreenCoreRecord extends ScreenCoreReader {
  update(id: string, values: Record<string, unknown>): Promise<ScreenCoreWriteResult>;
}

/** STU-CF-R3 B2. The tasks: `create` too, in a click only. Its values name a `project_id` that the viewer can see. */
interface ScreenCoreTasks extends ScreenCoreRecord {
  create(values: Record<string, unknown>): Promise<ScreenCoreWriteResult>;
}

/**
 * STU-CF-R3 C. What a screen asks the AI. `prompt` says which text to write, at most 4000 characters.
 * `data` is the JSON that the text is about. `max_tokens` caps the answer, at most 2000. Name no model
 * and no tier: the app picks the model, and a request that names one is refused.
 */
interface ScreenAiRequest {
  prompt: string;
  data?: unknown;
  max_tokens?: number;
}

/**
 * STU-CF-R3 C. The answer of the AI: plain text, and the tokens of the call. Show the text as text.
 * Never run it as code, and never put it in the HTML of the page.
 */
interface ScreenAiAnswer {
  text: string;
  usage: { tokens_in: number; tokens_out: number };
}

/**
 * STU-CF-R3 C. One model call as the viewer. Call `complete` in a click handler of the viewer: with
 * no click it is refused, because each call spends the AI credits of the company. A viewer who used
 * the monthly AI of this app, and a company with no credits, get a refusal with one sentence in
 * `reason`. A viewer of a shared app cannot ask the AI.
 */
interface ScreenAi {
  complete(request: ScreenAiRequest): Promise<ScreenAiAnswer>;
}

/**
 * STU-CF-R3 D. The file that the app kept. `mime` is the type that the app read from the bytes of the
 * file, never from its name. The `file` field of the record now holds `{id}`.
 */
interface ScreenFileResult {
  ok: boolean;
  file: { id: string; name: string; mime: string; size_bytes: number };
}

/**
 * STU-CF-R3 D. The files of the app. `upload(object, id, field, file)` puts ONE file into the `file`
 * field `field` of the record `id` of the object `object`, as the viewer, and the file replaces the one
 * that the field held. `file` is a `File` of an `<input type="file">`, a `Blob`, or
 * `{name, bytes}` with an `ArrayBuffer`. Call it in a click handler of the viewer: with no click it is
 * refused. A file is a PDF, a PNG or a JPEG of at most 10,000,000 bytes. The app reads the type from
 * the bytes, so a file of another type is refused, whatever its name says. The name holds 1 to 255
 * characters, with no slash. The app must declare a plain `object:<object>.update`. A viewer of a
 * shared app cannot upload.
 */
interface ScreenFiles {
  upload(object: string, id: string, field: string,
    file: Blob | { name: string; bytes: ArrayBuffer }): Promise<ScreenFileResult>;
}

interface ScreenSdk {
  door: {
    read(source: StudioSource): Promise<unknown>;
    run(action: string, args?: Record<string, unknown>): Promise<unknown>;
  };
  me(): Promise<ScreenViewer>;
  data(object: string): ScreenObject;
  ai: ScreenAi;
  files: ScreenFiles;
  records: {
    deals: ScreenCoreRecord;
    companies: ScreenCoreRecord;
    contacts: ScreenCoreRecord;
    tasks: ScreenCoreTasks;
    calendar: { list(args?: Record<string, unknown>): Promise<ScreenCoreAnswer> };
  };
  /** STU-CF-R3: tell the page what the first paint held. Old pages have none. */
  rendered?: (painted: boolean, note?: string) => void;
}

/** Tell the page that the first paint held something (`painted`), or nothing or a crash. Never throws. */
function reportRender(painted: boolean, note?: string): void {
  try {
    (window as unknown as { cc?: ScreenSdk }).cc?.rendered?.(painted, note);
  } catch {
    /* the report is best effort */
  }
}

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
      reportRender(!!root && rootPainted(root), root && rootPainted(root) ? undefined : "The screen drew nothing.");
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

/** The words of a refused change, from the error of the SDK: the reason of the door, or the code sentence. */
function refusedWords(err: unknown): string {
  const e = err as { reason?: unknown; message?: unknown } | null;
  if (e && typeof e.reason === "string" && e.reason) return e.reason;
  if (e && typeof e.message === "string" && e.message) return e.message;
  return "The change did not run.";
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
  return {
    scope: "screen:frame",
    async read(source: StudioSource): Promise<Row[]> {
      let rows: unknown;
      try {
        rows = await sdk().door.read(source);
      } catch (err) {
        logUnknownAction(err);
        throw err;
      }
      if (!Array.isArray(rows)) throw new Error("The door gave no rows.");
      // The rows also answer `ok`, `rows` and `records`, the shape a model often writes for a read (task 5554).
      return readResult(rows as Row[]);
    },
    async run(action: string, args?: Record<string, unknown>): Promise<ActionResult> {
      try {
        return resultOf(await sdk().door.run(action, args));
      } catch (err) {
        logUnknownAction(err);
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
    throw new Error("The file index.tsx has no default export of a component.");
  }
  const screen = createElement(Screen, { door: frameDoor() });
  ReactDOMClient.createRoot(el).render(
    createElement(ScreenBoundary, null, createElement(ToastProvider, null, screen), createElement(RenderBeacon)),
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
