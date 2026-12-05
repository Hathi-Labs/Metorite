"use client";

/**
 * LOOK-4b-2. Draws nothing. With `?layout_report=1` on the app page, it builds the layout report in
 * this browser and sets it on `window.__studioLayoutReport` (`lib/studio/layoutProbe.ts`).
 * On a failure it sets `window.__studioLayoutReportError`.
 * LOOK-4b-3: each width opens twice, once with no rows, to read the empty state of each view.
 * LOOK-4c-2: the page of the owner then sends the report of the first page to the gateway, once.
 * The hidden span gives each frame the hash of the draft that it drew. A viewer gets no span.
 */
import { useSearchParams } from "next/navigation";
import { useEffect } from "react";

import { DRAFT_HASH_ATTR, openFrame, probeAndSend, probeRequested } from "@/lib/studio/layoutProbe";
import type { LayoutReport } from "@/lib/studio/layoutReport";
import { sendLayoutReport } from "@/lib/studio/realDoor";

declare global {
  interface Window { __studioLayoutReport?: LayoutReport; __studioLayoutReportError?: string }
}

export default function LayoutProbe({ draftHash }: { draftHash?: string }) {
  const on = probeRequested(useSearchParams().toString());
  useEffect(() => {
    if (!on || window.top !== window) return;
    let live = true;
    const href = window.location.href;
    void probeAndSend({
      href,
      open: (w, empty) => openFrame(w, empty, href),
      send: sendLayoutReport,
      onReport: (r) => { window.__studioLayoutReport = r; },
      onError: (e) => { window.__studioLayoutReportError = String(e); },
      alive: () => live,
    });
    return () => { live = false; };
  }, [on]);
  return draftHash ? <span hidden {...{ [DRAFT_HASH_ATTR]: draftHash }} /> : null;
}
