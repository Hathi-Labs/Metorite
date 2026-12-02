"use client";

/**
 * CustomScreen — the code block of a Studio page (L1a, task 4785,
 * `ai_studio_rows/L1.md`, `ai_studio.md` §5.4).
 *
 * A custom screen is a map of TSX files from the UI kit. This block compiles
 * the files in the viewer's browser (`lib/studio/screenCompile.ts`, a worker,
 * never a server route), and runs the output in the one sandboxed frame of
 * `SandboxedHtml` with the kind `screen`: `sandbox="allow-scripts"` and nothing
 * else, `allow=""`, and `FRAME_CSP` with `connect-src 'none'`. It adds no srcdoc
 * of its own (`htmlSinks.test.ts`).
 *
 * What goes into the frame: the screen SDK of the bridge with this block's nonce
 * (`buildScreenSdk`), the prebuilt runtime and the kit CSS (D3), and the
 * compiled code. The scripts cross as JSON text (`frameMarkup`, S1). No token
 * and no cookie go in: each call of the screen goes to the broker of this page
 * (`useCcBridge` with `screenDispatcher`), which runs it on `door` with the
 * viewer's own session (D4). A link in the screen asks the page to open it, and
 * `onNavigate` gets only an in-app href (D5).
 *
 * The block fills a cell. It draws no rail, no app bar, no palette and no bell
 * (`ai_studio.md` §5.5 rule 7, `seams.test.ts`). A failed compile draws the error
 * state of the kit in the cell, and {@link ScreenCellBoundary} keeps a throw in
 * one cell from the rest of the page (D7). Only an author sees the file, the line
 * and the column. Fences: `lib/studio/customScreenFrame.test.ts` and
 * `e2e/studio-custom-screen.spec.ts`.
 */
import { Component, type ErrorInfo, type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";

import SandboxedHtml from "@/components/SandboxedHtml";
import StudioBlockState from "@/components/studio/StudioBlockState";
import {
  type BridgeCall,
  type BridgeDispatcher,
  type CcConsoleEvent,
  buildScreenSdk,
  newBridgeNonce,
  screenDispatcher,
  useCcBridge,
} from "@/app/build/apps/lib/ccBridge";
import type { StudioDataDoor } from "@/lib/studio/dataDoor";
import { frameMarkup, screenIconNames } from "@/lib/studio/frameRuntime";
import type { ScreenCodeError, ScreenFiles } from "@/lib/studio/screenCompile";

export interface CustomScreenProps {
  /** The id of the screen. The broker answers only a message that names it. */
  screenId: string;
  /** The source of the screen: each path to its text. `index.tsx` holds the default export. */
  files: ScreenFiles;
  /** The door of the viewer. Each `cc.door.read` of the screen runs on it. */
  door: StudioDataDoor;
  /** Opens an in-app href in this page, such as `router.push`. The broker passes nothing else. */
  onNavigate: (href: string) => void;
  /** The author of the screen sees the file, the line and the column of a failed compile. */
  author?: boolean;
  /** Each console error of the frame, for the author. */
  onConsoleEvent?: (e: CcConsoleEvent) => void;
}

type ScreenState =
  | { phase: "compiling" }
  | { phase: "failed"; error: ScreenCodeError }
  | { phase: "ready"; html: string; icons: string[] };

/** One compile: the inputs that start it. A state of an older job reads as compiling. */
interface ScreenJob {
  files: ScreenFiles;
  screenId: string;
  nonce: string;
  attempt: number;
}

/** The words of a failed screen. The code and its sentence come from `codeErrors.ts`. */
function ScreenFailure({ error, author, onRetry }: { error: ScreenCodeError; author: boolean; onRetry: () => void }) {
  // A second try helps only when the time ran out, or the runtime did not load.
  const retryable = error.code === "timeout" || error.code === "runtime_busy";
  return (
    <div data-screen-state="failed" data-screen-code={error.code} className="flex flex-col gap-2">
      <StudioBlockState
        shape="tile"
        noun="screen"
        loading={false}
        error={error.message}
        forbidden={false}
        rows={0}
        filtersActive={false}
        retryable={retryable}
        onRetry={retryable ? onRetry : undefined}
      />
      {author ? (
        <div className="rounded-lg border border-border bg-card p-2 text-xs text-muted-foreground">
          <p>
            <span className="font-mono text-foreground">{error.code}</span>: {error.message}
          </p>
          {error.problems?.length ? (
            <ul className="mt-1 space-y-0.5 font-mono break-words" data-screen-problems="">
              {error.problems.slice(0, 10).map((p, i) => (
                <li key={i}>
                  {p.file}:{p.line}:{p.column} {p.text}
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

export default function CustomScreen({ screenId, files, door, onNavigate, author = false, onConsoleEvent }: CustomScreenProps) {
  const [nonce] = useState(newBridgeNonce);
  const [attempt, setAttempt] = useState(0);
  const job = useMemo<ScreenJob>(() => ({ files, screenId, nonce, attempt }), [files, screenId, nonce, attempt]);
  const [done, setDone] = useState<{ job: ScreenJob; state: ScreenState } | null>(null);
  const state: ScreenState = done && done.job === job ? done.state : { phase: "compiling" };
  const frameRef = useRef<HTMLIFrameElement | null>(null);
  const getFrame = useCallback(() => frameRef.current, []);
  const navRef = useRef(onNavigate);
  // One dispatcher for each door, so the limits of the frame hold across renders.
  const doorDispatcher = useRef<BridgeDispatcher | null>(null);
  useEffect(() => {
    navRef.current = onNavigate;
  });
  useEffect(() => {
    doorDispatcher.current = screenDispatcher({ door, navigate: (href) => navRef.current(href) });
  }, [door]);
  const dispatcher = useCallback<BridgeDispatcher>(
    (call: BridgeCall) => (doorDispatcher.current ? doorDispatcher.current(call) : Promise.reject(new Error("The screen is not ready."))),
    [],
  );
  useCcBridge(screenId, { mode: "live", nonce, getFrame, dispatcher, onConsoleEvent });

  useEffect(() => {
    let live = true;
    const setState = (next: ScreenState) => {
      if (live) setDone({ job, state: next });
    };
    const { files, screenId, nonce } = job;
    (async () => {
      // The compiler loads only when a code block mounts (D2).
      const mod = await import("@/lib/studio/screenCompile");
      let runtime;
      try {
        runtime = await mod.loadScreenRuntime();
      } catch (err) {
        const text = err instanceof Error ? err.message : String(err);
        setState({ phase: "failed", error: mod.codeError("compile_failed", [{ file: mod.SCREEN_ENTRY, line: 1, column: 1, text }]) });
        return;
      }
      const result = await mod.screenCompiler().compile(files, runtime.version);
      if (!result.ok) {
        setState({ phase: "failed", error: result.error });
        return;
      }
      const html = buildScreenSdk({ slug: screenId, nonce }) + frameMarkup([runtime.js, result.js], runtime.css);
      setState({ phase: "ready", html, icons: screenIconNames(files) });
    })();
    return () => {
      live = false;
    };
  }, [job]);

  if (state.phase === "failed") {
    return <ScreenFailure error={state.error} author={author} onRetry={() => setAttempt((n) => n + 1)} />;
  }
  if (state.phase === "compiling") {
    return (
      <div data-screen-state="compiling">
        <StudioBlockState shape="tile" noun="screen" loading error={null} forbidden={false} rows={0} filtersActive={false} />
      </div>
    );
  }
  return (
    <div data-screen-state="ready" data-screen-id={screenId}>
      <SandboxedHtml html={state.html} kind="screen" iconNames={state.icons} iframeRef={frameRef} />
    </div>
  );
}

interface BoundaryProps {
  children: ReactNode;
  /** What the cell holds, in the plural and in lower case. */
  noun?: string;
}

/**
 * The boundary of one cell of a page (D7). A cell that throws while it draws
 * shows the error state of the kit, and each other cell still draws.
 */
export class ScreenCellBoundary extends Component<BoundaryProps, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError(): { failed: boolean } {
    return { failed: true };
  }
  componentDidCatch(err: unknown, info: ErrorInfo): void {
    console.error(err, info.componentStack ?? "");
  }
  render(): ReactNode {
    if (!this.state.failed) return this.props.children;
    return (
      <div data-screen-state="crashed">
        <StudioBlockState
          shape="tile"
          noun={this.props.noun ?? "screen"}
          loading={false}
          error="The cell stopped."
          forbidden={false}
          rows={0}
          filtersActive={false}
          retryable={false}
        />
      </div>
    );
  }
}
