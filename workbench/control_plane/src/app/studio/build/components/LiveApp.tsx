"use client";

/**
 * The Live view of the Studio IDE (STU-RUN-2, task 6019, `ai_studio.md` §6.3): the PUBLISHED app on its real data.
 *
 * It draws the same frame as the page of the app (`package-preview/AppFrame.tsx`, `embedded`), on the same real
 * door (`createDoorKeeper`). So a read is a real read, a change is saved, and a write of a custom screen asks with
 * the same card. The gateway picks the version (`getLivePackage`), and it runs that version for the owner too.
 *
 * ⚠️ An answer that does not say `live` never draws here. The draft must never show under the word Live.
 */
import { useEffect, useMemo, useState } from "react";

import AppConnectCard from "@/components/studio/AppConnectCard";
import RecordsStatus from "@/components/studio/RecordsStatus";
import { EmptyState } from "@/components/EmptyState";
import { useStudioCodeFirstOn } from "@/lib/shell/shellPrefs";
import { LIVE_FAILED } from "@/lib/studio/draftLive";
import { APP_PAGE_KEY_PREFIX } from "@/lib/studio/liveKey";
import { previewControls } from "@/lib/studio/packagePreview";
import { createDoorKeeper, getLivePackage } from "@/lib/studio/realDoor";
import { useCachedResource } from "@/lib/useCachedResource";

import AppFrame from "../../package-preview/AppFrame";
import DeviceFrame from "./DeviceFrame";

/** The Live view deletes no app. */
const NOTHING = () => {};

export interface LiveAppProps {
  pkg: string;
  /** The published version. A publish gives a new one, so the view reads the app again. */
  version: number;
  device: "desktop" | "phone";
  /** How the read of the published app stands, for the state of the bar. */
  onRead?: (read: LiveRead) => void;
}

export type LiveRead = "loading" | "ready" | "failed";

export default function LiveApp({ pkg, version, device, onRead }: LiveAppProps) {
  const codeFirst = useStudioCodeFirstOn();
  // A publish drops each key with this prefix (`lib/studio/publish.ts`).
  const read = useCachedResource(`${APP_PAGE_KEY_PREFIX}${pkg}:live:${version}`, () => getLivePackage(pkg));
  const [keeper] = useState(() => createDoorKeeper());
  const detail = read.data?.live === true ? read.data : null;
  const controls = useMemo(() => (detail ? previewControls(detail.access, detail.actions, detail.can) : null), [detail]);
  const door = detail && controls ? keeper(pkg, controls.actions, codeFirst, detail.connectionReads) : null;
  // An answer that is not the published app is a failed read too.
  const state: LiveRead = detail ? "ready" : read.error || read.data !== undefined ? "failed" : "loading";
  useEffect(() => { onRead?.(state); }, [onRead, state]);
  if (!detail || !controls || !door) {
    return state === "failed"
      ? <EmptyState icon="TriangleAlert" message={LIVE_FAILED} action={{ label: "Retry", icon: "RefreshCw", onClick: read.refresh }} />
      : <div className="p-4"><RecordsStatus loading error={null} onRetry={read.refresh} /></div>;
  }
  return (
    <DeviceFrame device={device}>
      <AppFrame embedded untitled pkg={pkg} detail={detail} door={door} controls={controls} onDeleted={NOTHING}
        above={<AppConnectCard pkg={pkg} />} />
    </DeviceFrame>
  );
}
