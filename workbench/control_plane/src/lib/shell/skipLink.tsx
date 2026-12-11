"use client";

/**
 * The skip link of an Aroh frame (`aroh_look.md` §6a, decision 23).
 *
 * It is the first link of the frame. It jumps over the sidebar and the header
 * to the page region, and it shows only with the keyboard focus on it. It
 * moves the focus itself, so the address keeps no fragment and the app router
 * sees no navigation.
 *
 * The page region is not focusable. `focusLandmark` lends it a `tabindex` for
 * the jump and removes it on blur, so a later click on the page leaves the
 * focus on `<body>`, as each page expects.
 *
 * It reads no brand. `AppShell` draws it only in an Aroh build.
 * Fence: `arohShell.test.ts` ("starts each Aroh frame with a skip link").
 */
import { focusLandmark } from "@/components/ui/Modal";

/** The id of the page region in an Aroh frame. The skip link points at it. */
export const MAIN_CONTENT_ID = "main-content";

export function SkipToContent() {
  return (
    <a
      href={`#${MAIN_CONTENT_ID}`}
      data-skip-link=""
      onClick={(e) => {
        const main = document.getElementById(MAIN_CONTENT_ID);
        if (!main) return;
        e.preventDefault();
        focusLandmark(main);
      }}
      className="cc-link sr-only rounded-xl border border-border bg-card px-4 py-2 text-sm font-semibold text-foreground shadow-lg focus:not-sr-only focus:absolute focus:left-3 focus:top-3 focus:z-[5]"
    >
      Skip to content
    </a>
  );
}
