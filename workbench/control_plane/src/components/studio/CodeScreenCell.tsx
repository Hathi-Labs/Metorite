"use client";

/**
 * CodeScreenCell — the `code` view of a Studio app page (L1b, task 4877,
 * `ai_studio_rows/L1.md`).
 *
 * It reads the files and the entry of one screen (`lib/studio/screenFiles.ts`, L1b-2 D9) and draws them through
 * the one code block, `CustomScreen`, inside `ScreenCellBoundary`. It adds no compile
 * path, no bridge, no door and no frame (`seams.test.ts`): `CustomScreen` owns all four,
 * and each `cc.door.read` runs on the door of the app page.
 *
 * The page of an app reads the version that runs through `/screen`, for the owner too (D4, STU-RUN-2). Only a
 * place that says `from="draft"` reads the draft files of G8a. The owner sees the file, the line and the column of
 * a failed compile.
 * A refusal, a missing screen and a failed read each draw the state of the kit in the
 * cell, and each other cell still draws.
 *
 * STU-L1c D4. A `cc.door.run` of the screen opens ONE request through the door (`ask=1`), and
 * the cell draws the one card, `AppRequestCard`, under the frame (`useScreenAsk`). Approve
 * spends the request once, and the screen gets the answer. A viewer of an install gets
 * `read_only` from the gateway for a write of the app's own store, as a built-in block does. SHARE-1f-2: with `can`, a
 * click write of a role runs, and no card opens for an object write of a viewer, because the gateway refuses that ask. A
 * core write (BRAIN-8c) opens the card for a viewer too, and the CRM or Projects decides with the viewer's own access.
 */
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import CustomScreen, { ScreenCellBoundary, ScreenFailure } from "@/components/studio/CustomScreen";
import { useScreenAsk } from "@/components/studio/ScreenAskCard";
import StudioBlockState from "@/components/studio/StudioBlockState";
import Button from "@/components/ui/Button";
import type { StudioDataDoor } from "@/lib/studio/dataDoor";
import type { PickWords } from "@/lib/studio/filePick";
import type { Rights } from "@/lib/studio/memberCan";
import type { PackageAccess } from "@/lib/studio/realDoor";
import { type HeldScreen, type ScreenFrom, type ScreenLoad, loadScreen, nextScreen, screenCacheKey, screenText } from "@/lib/studio/screenFiles";
import { useCachedResource } from "@/lib/useCachedResource";

/**
 * L1b: the code view draws only when `NEXT_PUBLIC_STUDIO_CODE_SCREENS` is `1` at build time. Off, the
 * app page draws the "not built" card in the cell. The literal read lets Next inline it (`publicFlags.test.ts`).
 */
export const CODE_SCREENS_ON = process.env.NEXT_PUBLIC_STUDIO_CODE_SCREENS === "1";

/** A link of a screen does not leave the Studio editor. */
const STAY = () => {};

export interface CodeScreenCellProps {
  pkg: string;
  access: PackageAccess;
  /** Which files to draw (STU-RUN-2): the version that runs, or the draft. The caller always says it. */
  from: ScreenFrom;
  /** The `screen` of the view: the file `screens/<Name>.tsx`, or the old folder `screens/<name>/` (L1b-2 D9). */
  screen: string;
  door: StudioDataDoor;
  /**
   * The `sha` of the draft files, or `liveScreenVersion` of a live app. A new one reads the screen again, so a
   * file written after the mount shows, and so does the screen of a new version. The old screen stays until
   * the new files arrive.
   */
  version?: string | null;
  /**
   * STU-RUN-2. True inside the Studio editor: a link of the screen does not leave the editor. Such a move asks nothing,
   * so it would lose the code that the member did not save.
   */
  stay?: boolean;
  /** SHARE-1f-2. Who draws the page, and what a viewer may write (`can`). Absent: the frame decides nothing itself. */
  rights?: Rights;
  /** STU-FILE Q6. The app name and the field labels of the button "Choose a file for <field> in <app>". */
  pickWords?: PickWords;
}

function ScreenRead({ pkg, access, from, screen, door, version = null, stay = false, rights, pickWords }: CodeScreenCellProps) {
  const router = useRouter();
  const ask = useScreenAsk(door);
  const read = useCachedResource<ScreenLoad>(screenCacheKey(pkg, from, screen, version),
    () => loadScreen(pkg, from, screen), { revalidateOnFocus: false });
  const load = read.data;
  // A read that gives the same files keeps the same map, so the frame does not mount again. That holds over a
  // new `version` too: a publish that changed no file restarts no screen.
  const text = useMemo(() => screenText(load), [load]);
  const [held, setHeld] = useState<HeldScreen | null>(null);
  const shown = nextScreen(held, `${from}:${pkg}:${screen}`, load, text);
  if (shown !== held) setHeld(shown);
  const source = shown?.source ?? null;
  if (source) {
    return (
      <div data-code-screen-cell="">
        {load?.kind === "failed" ? (
          <div role="status" className="mb-2 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            The newest version of this screen did not load. You may see an older one.
            <Button variant="secondary" size="sm" onClick={read.refresh}>Try again</Button>
          </div>
        ) : null}
        <CustomScreen screenId={`screen:${screen}`} files={source.files} entry={source.entry} door={door} author={access === "owner"}
          onNavigate={stay ? STAY : (href) => router.push(href)} onAsk={ask.onAsk} rights={rights} pickWords={pickWords} />
        {ask.card}
      </div>
    );
  }
  // L1d D2: a refusal of the read (`code_paused`, `not_approved`) draws the words of its code, so the
  // member reads who can act. Neither code is retryable.
  if (load?.kind === "refused") {
    return <ScreenFailure error={{ code: load.code, message: load.message }} author={access === "owner"} onRetry={() => undefined} />;
  }
  // The kit draws each other state. A missing screen and the one 404 are not found, and a failed read gets Retry.
  const failed = load?.kind === "failed" || (!load && !!read.error);
  return (
    <div data-screen-state={load?.kind ?? (read.error ? "failed" : "loading")}>
      <StudioBlockState shape="tile" noun="screen" loading={!load && !read.error}
        error={failed ? (load?.kind === "failed" ? load.message : read.error) : null}
        forbidden={false} missing={load?.kind === "missing" || load?.kind === "off"}
        rows={0} filtersActive={false} retryable={failed} onRetry={failed ? read.refresh : undefined} />
    </div>
  );
}

export default function CodeScreenCell(props: CodeScreenCellProps) {
  return (
    <ScreenCellBoundary>
      <ScreenRead {...props} />
    </ScreenCellBoundary>
  );
}
