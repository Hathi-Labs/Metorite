"use client";

/**
 * The running app in the middle of the one Studio IDE (STU-CF-R2, task 5548).
 *
 * Interaction: the member sees the app of the draft as it runs, and presses its own buttons. A screen of the draft
 * files runs in the one sandboxed frame (`CustomScreen`), and the declared app draws in the app frame
 * (`PreviewTab`). Both read SAMPLE rows from the test door (`makeTestDoor`, task 6001): a create, an update and a
 * delete change the rows in memory, and the lists show it at once. A send, a connection, a workflow, AI and a file
 * upload stay refused, and the member reads "Not sent. This is the test view." One line over the app says so, with
 * a Reset that puts the sample rows back. With nothing built, the
 * middle says that the app appears as Mira builds it. With Select on, a click on a part of the app
 * puts the name of that part in Mira's composer.
 *
 * A screen draws from the STORED files, so typing in a file does not restart the app. A screen of a
 * sandboxed frame is one part for Select, because the page cannot read inside the frame.
 */
import { useCallback, useRef, useState } from "react";

import type { CcConsoleEvent } from "@/app/build/apps/lib/ccBridge";
import { EmptyState } from "@/components/EmptyState";
import CustomScreen, { ScreenCellBoundary } from "@/components/studio/CustomScreen";
import { ScreenFactContext, type ScreenFact } from "@/components/studio/screenFact";
import { runTestAsk } from "@/components/studio/screenAskModel";
import Button from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Skeleton";
import { APP_PAGE, FILES_FAILED, WAITING_LINE, partOf, type IdeScreen } from "@/lib/studio/ideShell";
import { TEST_LINE, type TestDoor } from "@/lib/studio/sampleRows";
import { useStudioCodeFirstOn } from "@/lib/shell/shellPrefs";
import { useTestDoor } from "@/lib/studio/useTestDoor";
import type { ScreenAskHandler } from "@/app/build/apps/lib/ccBridge";

import PreviewTab from "./PreviewTab";

export type StageDevice = "desktop" | "phone";

const APP_LOADING = "Loading the app…";

/** A link of a screen does not leave the IDE. */
const STAY = () => {};

export interface StageProps {
  pkg: string;
  manifest: unknown;
  /** The hash of the draft that shows. A new hash is a new door, so the sample rows read again. */
  hash: string;
  /** The `sha` of the stored draft files. A code view of the frame reads its screen again when it changes. */
  filesKey?: string | null;
  /** The app frame may read a declared MCP source (STU-I11b): true with no unsaved edit. */
  live: boolean;
  object: string | null;
  onObject: (name: string) => void;
  /** The page to draw: `APP_PAGE`, the name of a screen, or null when nothing is built. */
  page: string | null;
  /** The files are still on the way, or their read failed. Null: the page above is the truth. */
  status: "loading" | "failed" | null;
  onRetry: () => void;
  screens: readonly IdeScreen[];
  /** False when custom screens are off at build time. */
  screensOn: boolean;
  device: StageDevice;
  /** Run adds one, and the app starts again. */
  runKey: number;
  selecting: boolean;
  onSelected: (label: string) => void;
  onConsole: (e: CcConsoleEvent) => void;
  /** Task 6001. The frame on the stage says that it loaded, painted or died. The bar reads it for its state. */
  onFact?: (fact: ScreenFact) => void;
}

interface Box {
  key: string;
  label: string;
  left: number;
  top: number;
  width: number;
  height: number;
}

/** The place of an app that is not here: on its way, or not built yet. */
function Waiting({ line }: { line: string }) {
  return (
    <div className="flex h-full items-center justify-center p-6" data-app-waiting>
      <div className="w-full max-w-lg rounded-xl border border-dashed border-border bg-card/40 p-8">
        <p role="status" className="text-center text-sm text-muted-foreground">{line}</p>
        <div className="mt-5 space-y-2.5">
          <Skeleton className="h-3 w-2/5" />
          <Skeleton className="h-8 w-full" />
          <Skeleton className="h-8 w-11/12" />
          <Skeleton className="h-3 w-3/5" />
        </div>
      </div>
    </div>
  );
}

function ScreenRun({ screen, door, device, runKey, resetKey, screensOn, onConsole }: {
  screen: IdeScreen; door: TestDoor; device: StageDevice; runKey: number; resetKey: number;
  screensOn: boolean; onConsole: (e: CcConsoleEvent) => void;
}) {
  // Task 6001: a write of the screen runs on the memory of the test door, with no card. Nothing leaves the page.
  const onAsk = useCallback<ScreenAskHandler>((action, args, gone) => runTestAsk(door, action, args, gone), [door]);
  const phone = device === "phone";
  return (
    <div className="flex min-h-full flex-col items-center gap-2 p-4">
      <div data-part-label={screen.name} data-preview-frame={device}
        className={phone
          // The frame of a screen paints the page background, so the card paints it too.
          ? "shrink-0 overflow-y-auto rounded-3xl border-4 border-border bg-background p-2 shadow-lg"
          : "w-full max-w-3xl rounded-xl border border-border bg-background p-3 shadow-sm"}
        style={phone ? { width: 390, maxWidth: "100%", height: 780 } : undefined}>
        {screensOn ? (
          <ScreenCellBoundary key={`${screen.name}:${runKey}:${resetKey}`}>
            <CustomScreen key={`${screen.name}:${runKey}:${resetKey}`} screenId={`screen:${screen.name}`} files={screen.files} entry={screen.entry}
              door={door} author onNavigate={STAY} onConsoleEvent={onConsole} onAsk={onAsk} />
          </ScreenCellBoundary>
        ) : (
          <p role="status" className="p-4 text-sm text-muted-foreground">
            Custom screens are off in this workspace, so {screen.name} does not run here. Its code is in {screen.path}.
          </p>
        )}
      </div>
    </div>
  );
}

export default function Stage(p: StageProps) {
  // Task 6001: one test door for the stage. It keeps its rows over a save that keeps the tables.
  const codeFirst = useStudioCodeFirstOn();
  const test = useTestDoor(p.pkg, p.manifest, codeFirst);
  const wrap = useRef<HTMLDivElement | null>(null);
  const content = useRef<HTMLDivElement | null>(null);
  const screen = p.screens.find((s) => s.name === p.page) ?? null;
  const boxKey = `${p.page}:${p.device}:${p.runKey}`;
  const [box, setBox] = useState<Box | null>(null);
  const shown = box && box.key === boxKey ? box : null;

  /** The part of the app under the pointer, with its place in the stage. */
  const partAt = (x: number, y: number): Box | null => {
    const root = content.current;
    const outer = wrap.current;
    if (!root || !outer) return null;
    const hit = document.elementsFromPoint(x, y).find((n) => n !== root && root.contains(n));
    const part = partOf<HTMLElement>((hit as HTMLElement | undefined) ?? null, root, screen?.name ?? "the app");
    const r = (part.node ?? root).getBoundingClientRect();
    const o = outer.getBoundingClientRect();
    return { key: boxKey, label: part.label, left: r.left - o.left, top: r.top - o.top, width: r.width, height: r.height };
  };

  const shownLine = p.status === null && p.page !== null;
  return (
    <ScreenFactContext.Provider value={p.onFact ?? null}>
    <div ref={wrap} className="relative flex min-h-0 flex-1 flex-col overflow-hidden bg-background" data-stage={p.page ?? "waiting"}>
      {shownLine ? (
        <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-border px-3 py-1" data-test-line>
          <p role="status" className="text-xs text-muted-foreground">{TEST_LINE}</p>
          <Button variant="ghost" size="sm" icon="RotateCcw" title="Put the sample rows back" onClick={test.reset}>Reset</Button>
        </div>
      ) : null}
      <div ref={content} className="min-h-0 flex-1 overflow-auto" onScroll={() => setBox(null)}>
        {p.status === "loading" ? <Waiting line={APP_LOADING} /> : null}
        {p.status === "failed" ? (
          <EmptyState icon="TriangleAlert" message={FILES_FAILED} hint="Check the connection, then try again."
            action={{ label: "Retry", icon: "RefreshCw", onClick: p.onRetry }} />
        ) : null}
        {p.status === null && p.page === null ? <Waiting line={WAITING_LINE} /> : null}
        {p.page === APP_PAGE ? (
          <PreviewTab key={`${p.runKey}:${test.resetKey}`} testDoor={test.door} manifest={p.manifest} hash={p.hash} filesKey={p.filesKey} pkg={p.pkg} object={p.object} onObject={p.onObject}
            live={p.live} device={p.device} />
        ) : null}
        {screen ? (
          <ScreenRun screen={screen} door={test.door} device={p.device} runKey={p.runKey} resetKey={test.resetKey}
            screensOn={p.screensOn} onConsole={p.onConsole} />
        ) : null}
      </div>
      {p.selecting && p.page !== null ? (
        <div data-select-layer className="absolute inset-0 z-10 cursor-crosshair"
          onPointerMove={(e) => setBox(partAt(e.clientX, e.clientY))}
          onClick={(e) => {
            const picked = partAt(e.clientX, e.clientY);
            if (!picked) return;
            setBox(picked);
            p.onSelected(picked.label);
          }} />
      ) : null}
      {shown ? (
        <div data-selected-part className="pointer-events-none absolute z-20 rounded-md border-2 border-primary"
          style={{ left: shown.left, top: shown.top, width: shown.width, height: shown.height }}>
          <span className="absolute -top-0.5 left-1 -translate-y-full truncate rounded-t-md bg-primary px-1.5 text-[10px] font-medium text-primary-foreground">
            {p.selecting ? shown.label : "Selected"}
          </span>
        </div>
      ) : null}
    </div>
    </ScreenFactContext.Provider>
  );
}
