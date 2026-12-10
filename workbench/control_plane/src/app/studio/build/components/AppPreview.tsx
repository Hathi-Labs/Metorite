"use client";

/**
 * The app pane of the Studio IDE (ONE-2, `ai_studio.md` §6.3 and §6.7), behind
 * `NEXT_PUBLIC_STUDIO_IDE_APP`.
 *
 * The middle pane draws the real app frame of §5.5 (D219) with the DRAFT manifest: the rail, the app
 * bar, the pages, the records and the dialogs. It reuses `package-preview/AppFrame.tsx` in its draft
 * mode, so no second renderer exists. The rows are SAMPLE rows, and the door refuses every write
 * (`makeRefusingDoor`). The page says "Sample data. Nothing is saved."
 *
 * STU-I11b. The one exception: with `live`, the door is `createLivePreviewDoor` over the refusing
 * door. It sends ONE kind of call, a read of `mcp:<server>.<tool>` that the draft declares, with
 * `?preview=1`. A live answer adds the line "Live data from <server>. Nothing is sent." The line clears when a later live read of the server on the line is empty or fails. Its status node is always mounted, empty when no live answer stands. The gateway
 * resolves the STORED draft, so `live` is true only while the working copy has no unsaved edit.
 *
 * The switch sets the frame to the desktop width or to 390 px. Phone gives the phone frame, not a
 * squeezed desktop one: `ViewModeScope` tells the parts inside that they draw for a phone, and the
 * frame keeps its sheet of pages inside itself (`contained`), so the shell's drawer never opens.
 * A dialog of the app opens inside the phone frame (`lib/modalContainer.ts`): the frame is the
 * containing block of its `fixed` layer. A table stacks its rows by its own width (`DataGrid`), as
 * it does on a phone.
 *
 * The page, the tab and the open record live in the URL (`usePageState`). A save gives a new draft
 * hash and so a new door, and the frame draws the new draft on the same page and record.
 */
import { useMemo, useState } from "react";

import Tabs from "@/components/Tabs";
import { ViewModeScope } from "@/components/ViewModeProvider";
import { ModalContainerContext } from "@/lib/modalContainer";
import { draftDetail, frameControls, frameDoorActions, frameDoorFields, frameDoorSamples } from "@/lib/studio/draftFrame";
import { createLivePreviewDoor, type DeclaredAction } from "@/lib/studio/realDoor";
import { FRAME_SAMPLE_LABEL, liveLine, makeRefusingDoor, type TestDoor } from "@/lib/studio/sampleRows";
import { useStudioCodeFirstOn } from "@/lib/shell/shellPrefs";

import AppFrame from "../../package-preview/AppFrame";

/** The width of the phone frame, in px. */
export const PHONE_WIDTH = 390;
/** The height of the phone frame, in px. The pane scrolls when it is lower. */
export const PHONE_HEIGHT = 780;

export type PreviewDevice = "desktop" | "phone";

const DEVICES = [
  { id: "desktop", label: "Desktop", icon: "Monitor" },
  { id: "phone", label: "Phone", icon: "Smartphone" },
];

/** The app frame has nothing to delete in a draft. */
const NOTHING = () => {};

export interface AppPreviewProps {
  manifest: unknown;
  /** The draft hash. A new hash is a new door, so the sample rows read again. */
  hash: string;
  /** The `sha` of the stored draft files. A code view reads its screen again when it changes. */
  filesKey?: string | null;
  pkg: string;
  /**
   * STU-I11b. True only while the working copy is the stored draft (no unsaved edit). Then a
   * declared `mcp:` read goes to the live preview read of the gateway. False: every read is a sample.
   */
  live?: boolean;
  /** STU-CF-R2: the one IDE holds the Desktop and Phone switch. With it, the pane draws no switch of its own. */
  device?: PreviewDevice;
  /**
   * Task 6001. The test door of the Studio IDE. With it, the frame reads and writes sample rows in memory, and the
   * pane draws no sample line, because the stage draws the one line over the app. Absent: the refusing door, as before.
   */
  testDoor?: TestDoor;
}

/** The `actions` of a draft manifest, or none. */
function draftActions(manifest: unknown): DeclaredAction[] | undefined {
  const a = manifest && typeof manifest === "object" ? (manifest as { actions?: unknown }).actions : undefined;
  return Array.isArray(a) ? (a as DeclaredAction[]) : undefined;
}

/** STU-I11b-1. A live read that ends empty or fails clears the line only when the key AND the server are those of the line. */
export function clearLive(cur: { key: string; server: string } | null, key: string, server: string) {
  return cur?.key === key && cur.server === server ? null : cur;
}

export default function AppPreview({ manifest, hash, filesKey = null, pkg, live = false, device: outer, testDoor }: AppPreviewProps) {
  const [own, setDevice] = useState<PreviewDevice>("desktop");
  const device = outer ?? own;
  const detail = useMemo(() => draftDetail(pkg, manifest), [pkg, manifest]);
  const controls = useMemo(() => frameControls(detail), [detail]);
  // The server of the last live answer. A new draft (a new hash) or a new package drops it.
  const [liveFrom, setLiveFrom] = useState<{ key: string; server: string } | null>(null);
  const key = `${pkg}:${hash}`;
  // STU-LAND (task 5554): the code-first parts of the sample door (the app's own rows first, the sample
  // viewer, the vet) only on the fact of the org. Off, the pane draws main's rows.
  const codeFirst = useStudioCodeFirstOn();
  const door = useMemo(() => {
    const base = testDoor ?? makeRefusingDoor(key, frameDoorFields(manifest), {
      samples: frameDoorSamples(manifest), actions: frameDoorActions(manifest), codeFirst,
    });
    if (!live) return base;
    return createLivePreviewDoor({
      packageId: pkg, actions: draftActions(manifest), base, onLive: (server) => setLiveFrom({ key, server }),
      onNotLive: (server) => setLiveFrom((cur) => clearLive(cur, key, server)),
    });
  }, [key, pkg, manifest, live, codeFirst, testDoor]);
  const liveServer = live && liveFrom?.key === key ? liveFrom.server : null;
  const phone = device === "phone";
  // The phone frame, once it mounts. Its dialogs draw in it.
  const [phoneBox, setPhoneBox] = useState<HTMLDivElement | null>(null);

  return (
    <div className="flex h-full min-h-0 flex-col" data-app-preview={device}>
      {testDoor ? (
        // Task 6001: the stage draws the one line over the app. Here stays the live line only, always mounted and empty with no live answer.
        <span role="status" className="shrink-0 px-3 py-1.5 text-xs text-muted-foreground empty:hidden">{liveServer ? liveLine(liveServer) : ""}</span>
      ) : (
        <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-border px-3 py-1.5">
          {outer ? null : (
            <Tabs tabs={DEVICES} activeTab={device} onTabChange={(id) => setDevice(id === "phone" ? "phone" : "desktop")}
              variant="segmented" chrome="inline" />
          )}
          <span role="status" className="text-xs text-muted-foreground">{FRAME_SAMPLE_LABEL}</span>
          {/* Always mounted, so a screen reader hears the line arrive. In a narrow pane the line can still wrap to a second row. */}
          <span role="status" className="text-xs text-muted-foreground">{liveServer ? liveLine(liveServer) : ""}</span>
        </div>
      )}
      <div className={`flex min-h-0 flex-1 flex-col ${phone ? "items-center overflow-y-auto bg-muted py-3" : ""}`}>
        <div data-preview-frame={device} ref={phone ? setPhoneBox : undefined}
          className={phone ? "flex shrink-0 flex-col overflow-hidden rounded-3xl border-4 border-border bg-background shadow-lg" : "flex min-h-0 flex-1 flex-col"}
          style={phone ? { width: PHONE_WIDTH, maxWidth: "100%", height: PHONE_HEIGHT, contain: "layout paint" } : undefined}>
          <ModalContainerContext.Provider value={phone ? phoneBox : null}>
            <ViewModeScope mobile={phone}>
              <AppFrame draft untitled={!!testDoor} filesKey={filesKey} pkg={pkg} detail={detail} door={door} controls={controls} onDeleted={NOTHING} />
            </ViewModeScope>
          </ModalContainerContext.Provider>
        </div>
      </div>
    </div>
  );
}
