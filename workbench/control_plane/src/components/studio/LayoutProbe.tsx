"use client";

/**
 * LOOK-4b-2. Draws nothing. With `?layout_report=1` on the app page, it builds the layout report in
 * this browser and sets it on `window.__studioLayoutReport` (`lib/studio/layoutProbe.ts`).
 * On a failure it sets `window.__studioLayoutReportError`. It makes no request.
 * LOOK-4b-3: each width opens twice, once with no rows, to read the empty state of each view.
 */
import { useSearchParams } from "next/navigation";
import { useEffect } from "react";

import { openFrame, probeRequested, runLayoutReport } from "@/lib/studio/layoutProbe";
import type { LayoutReport } from "@/lib/studio/layoutReport";

declare global {
  interface Window { __studioLayoutReport?: LayoutReport; __studioLayoutReportError?: string }
}

export default function LayoutProbe() {
  const on = probeRequested(useSearchParams().toString());
  useEffect(() => {
    if (!on || window.top !== window) return;
    let live = true;
    runLayoutReport((w, empty) => openFrame(w, empty)).then(
      (r) => { if (live) window.__studioLayoutReport = r; },
      (e: unknown) => { if (live) window.__studioLayoutReportError = String(e); },
    );
    return () => { live = false; };
  }, [on]);
  return null;
}
