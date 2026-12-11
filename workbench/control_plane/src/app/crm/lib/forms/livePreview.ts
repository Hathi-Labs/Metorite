// ── The preview of unsaved edits (CRM-FORMS WF-1a, task 5891) ──────────────
//
// The editor shows the page that the server draws for the edits of this
// moment. This file holds the parts with no React, so a test can run them.

import { readyLanding } from "./landing";
import { toInput, type FormModel } from "./editorState";
import type { FormPreviewIn } from "./types";

/** How long the member must stop before the page loads again. */
export const PREVIEW_DELAY_MS = 400;
/** The widths of the two frames, in CSS pixels of the page. */
export const FRAME_WIDTHS = { desktop: 720, phone: 360 } as const;
export type FrameKind = keyof typeof FRAME_WIDTHS;
/** The desktop frame of a landing page: it has room for two columns (WF-4). */
export const LANDING_DESKTOP = 1040;

/** The width of a frame in CSS pixels of the page. */
export const frameWidth = (kind: FrameKind, wide = false): number => (kind === "desktop" && wide ? LANDING_DESKTOP : FRAME_WIDTHS[kind]);

/** The keys that change the page. An owner or a tag changes nothing that a visitor sees. */
export function previewInput(m: FormModel): FormPreviewIn {
  const { name, fields, show_marketing_box, privacy_contact, design, landing } = toInput(m);
  return { name, fields, show_marketing_box, privacy_contact, design, landing: readyLanding(landing) };
}

/** A phone shows smaller than life, so that more of a long form fits in the frame. */
const MOST: Record<FrameKind, number> = { desktop: 1, phone: 0.78 };

/** A pane under this width (CSS pixels) shows the Phone page by default, at true size. */
export const NARROW_PANE = 480;
/** With "click the page" on, a pane from here to `WIDE_PANE` shows the settings beside a Phone page (WF-3b). Tailwind's @3xl and @4xl. */
export const SIDE_PANE = 768;
export const WIDE_PANE = 896;

/** The page to show before the member picks one. An unmeasured pane (0) counts as wide. */
export function defaultKind(pane: number): FrameKind {
  return pane > 0 && pane < NARROW_PANE ? "phone" : "desktop";
}

/**
 * Shrink a page of `kind` into `room`, so it is never wider than `room`. It never grows.
 * In a narrow pane the phone page shows at true size, and a wider pane keeps it smaller than life.
 */
export function frameScale(room: number, kind: FrameKind, narrow = false, wide = false): number {
  const width = frameWidth(kind, wide);
  const most = kind === "phone" && narrow ? 1 : MOST[kind];
  return Math.min(most, room > 0 && room < width ? room / width : 1);
}

/** The left offset of a phone page that is scaled from its top left corner, so that it centres in `room` (WF-6b). */
export function frameOffset(room: number, kind: FrameKind, scale: number, wide = false): number {
  return kind === "phone" ? Math.max(0, (room - frameWidth(kind, wide) * scale) / 2) : 0;
}

/**
 * Load the page after `delay`. The function that it returns stops the wait and
 * the request, so the answer of an old edit never lands over a newer one.
 */
export function startPreview(
  load: (signal: AbortSignal) => Promise<string>,
  delay: number,
  on: { page: (html: string) => void; fail: () => void },
): () => void {
  const ctl = new AbortController();
  const timer = setTimeout(() => {
    load(ctl.signal).then(
      (html) => {
        if (!ctl.signal.aborted) on.page(html);
      },
      () => {
        if (!ctl.signal.aborted) on.fail();
      },
    );
  }, delay);
  return () => {
    clearTimeout(timer);
    ctl.abort();
  };
}
