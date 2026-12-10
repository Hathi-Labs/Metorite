"use client";

/**
 * The running app in the middle of the one Studio IDE (STU-CF-R2, task 5548).
 *
 * Interaction: the member sees the app of the draft as it runs. A screen of the draft files runs in
 * the one sandboxed frame (`CustomScreen`), and the declared app draws in the app frame
 * (`PreviewTab`). Both read SAMPLE rows from a door that refuses each write. With nothing built, the
 * middle says that the app appears as Mira builds it. With Select on, a click on a part of the app
 * puts the name of that part in Mira's composer.
 *
 * A screen draws from the STORED files, so typing in a file does not restart the app. A screen of a
 * sandboxed frame is one part for Select, because the page cannot read inside the frame.
 */
import { useMemo, useRef, useState } from "react";

import type { CcConsoleEvent } from "@/app/build/apps/lib/ccBridge";
import { EmptyState } from "@/components/EmptyState";
import CustomScreen, { ScreenCellBoundary } from "@/components/studio/CustomScreen";
import { Skeleton } from "@/components/ui/Skeleton";
import { frameDoorActions, frameDoorFields, frameDoorSamples } from "@/lib/studio/draftFrame";
import { pickWordsOf } from "@/lib/studio/filePick";
import { APP_PAGE, FILES_FAILED, WAITING_LINE, partOf, type IdeScreen } from "@/lib/studio/ideShell";
import { FRAME_SAMPLE_LABEL, makeRefusingDoor } from "@/lib/studio/sampleRows";
import { useStudioCodeFirstOn } from "@/lib/shell/shellPrefs";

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

function ScreenRun({ screen, pkg, manifest, hash, device, runKey, screensOn, onConsole }: {
  screen: IdeScreen; pkg: string; manifest: unknown; hash: string; device: StageDevice; runKey: number;
  screensOn: boolean; onConsole: (e: CcConsoleEvent) => void;
}) {
  // STU-LAND (task 5554): the code-first parts of the sample door only on the fact of the org.
  const codeFirst = useStudioCodeFirstOn();
  const door = useMemo(() => makeRefusingDoor(`${pkg}:${hash}:${runKey}`, frameDoorFields(manifest), {
    samples: frameDoorSamples(manifest), actions: frameDoorActions(manifest), codeFirst,
  }), [pkg, hash, manifest, runKey, codeFirst]);
  const phone = device === "phone";
  // STU-FILE Q6: the words of the button "Choose a file for <field> in <app>", from the draft manifest.
  const pickWords = useMemo(() => {
    const m = manifest && typeof manifest === "object" ? (manifest as { name?: unknown }) : {};
    const fields = frameDoorFields(manifest);
    return pickWordsOf(typeof m.name === "string" ? m.name : "", Object.entries(fields).map(([name, f]) => ({ name, fields: f })));
  }, [manifest]);
  return (
    <div className="flex min-h-full flex-col items-center gap-2 p-4">
      <div data-part-label={screen.name} data-preview-frame={device}
        className={phone
          // The frame of a screen paints the page background, so the card paints it too.
          ? "shrink-0 overflow-y-auto rounded-3xl border-4 border-border bg-background p-2 shadow-lg"
          : "w-full max-w-3xl rounded-xl border border-border bg-background p-3 shadow-sm"}
        style={phone ? { width: 390, maxWidth: "100%", height: 780 } : undefined}>
        {screensOn ? (
          <ScreenCellBoundary key={`${screen.name}:${runKey}`}>
            <CustomScreen key={`${screen.name}:${runKey}`} screenId={`screen:${screen.name}`} files={screen.files} entry={screen.entry}
              door={door} author onNavigate={STAY} onConsoleEvent={onConsole} pickWords={pickWords} />
          </ScreenCellBoundary>
        ) : (
          <p role="status" className="p-4 text-sm text-muted-foreground">
            Custom screens are off in this workspace, so {screen.name} does not run here. Its code is in {screen.path}.
          </p>
        )}
      </div>
      <p className="text-[11px] text-muted-foreground">{FRAME_SAMPLE_LABEL}</p>
    </div>
  );
}

export default function Stage(p: StageProps) {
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

  return (
    <div ref={wrap} className="relative min-h-0 flex-1 overflow-hidden bg-background" data-stage={p.page ?? "waiting"}>
      <div ref={content} className="h-full overflow-auto" onScroll={() => setBox(null)}>
        {p.status === "loading" ? <Waiting line={APP_LOADING} /> : null}
        {p.status === "failed" ? (
          <EmptyState icon="TriangleAlert" message={FILES_FAILED} hint="Check the connection, then try again."
            action={{ label: "Retry", icon: "RefreshCw", onClick: p.onRetry }} />
        ) : null}
        {p.status === null && p.page === null ? <Waiting line={WAITING_LINE} /> : null}
        {p.page === APP_PAGE ? (
          <PreviewTab key={p.runKey} manifest={p.manifest} hash={p.hash} filesKey={p.filesKey} pkg={p.pkg} object={p.object} onObject={p.onObject}
            live={p.live} device={p.device} />
        ) : null}
        {screen ? (
          <ScreenRun screen={screen} pkg={p.pkg} manifest={p.manifest} hash={p.hash} device={p.device} runKey={p.runKey}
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
  );
}
