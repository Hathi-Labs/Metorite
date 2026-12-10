// ── The preview of unsaved edits (CRM-FORMS WF-1a, task 5891) ──────────────
//
// The editor shows the page that the server draws for the edits of this
// moment. This file holds the parts with no React, so a test can run them.

import { toInput, type FormModel } from "./editorState";
import type { FormPreviewIn } from "./types";

/** How long the member must stop before the page loads again. */
export const PREVIEW_DELAY_MS = 400;
/** The widths of the two frames, in CSS pixels of the page. */
export const FRAME_WIDTHS = { desktop: 720, phone: 360 } as const;
export type FrameKind = keyof typeof FRAME_WIDTHS;

/** The keys that change the page. An owner or a tag changes nothing that a visitor sees. */
export function previewInput(m: FormModel): FormPreviewIn {
  const { name, fields, show_marketing_box, privacy_contact, design } = toInput(m);
  return { name, fields, show_marketing_box, privacy_contact, design };
}

/** Shrink a page of `width` into `room`. It never grows, and an unmeasured room changes nothing. */
export function frameScale(room: number, width: number): number {
  return room > 0 && room < width ? room / width : 1;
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
