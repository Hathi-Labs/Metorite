/**
 * The page-scoped header — one title treatment for every surface.
 *
 * Spec: `workbench/control_plane/DESIGN_SYSTEM.md` · `AGENTS.md` rule 1
 * (every app is a projection of one product, never a surface with its own
 * look).
 *
 * **Measured 2026-09-21, and this is why it exists.** The `<h1>` across
 * People, Projects and Settings came in EIGHT spellings, from
 * `text-xs font-medium text-muted-foreground` to
 * `text-lg font-semibold`. The People app alone carried three: `text-sm
 * font-semibold` on the directory, `text-sm font-medium` on four surfaces,
 * and `text-lg font-semibold` on three more. Tab across them and the title
 * changes size.
 *
 * Nothing was broken. It simply did not read as one product, which is the
 * failure `AGENTS.md` rule 1 names and which nothing in the conformance
 * suite could see — it checks eight regexes, and none of them is a heading.
 *
 * ⚠️ **This is the PAGE header, not the app bar.** Every app opens with
 * `AppTopBar`, a slim `h-10` bar that carries the app's name as its one
 * `<h1>` (owner, 2026-10-10). This component is what goes *inside* the app,
 * above one page's content, so its title is an `<h2>`. A surface that has
 * both gets the bar from its layout and the header from here.
 *
 * **Three parts, and only the title is required:**
 *
 * - `title` — what this surface is. One line, truncated rather than wrapped,
 *   because a heading that reflows moves everything under it. `wrapTitle`
 *   wraps it instead, for a title that a reader must see whole (the name of
 *   an app that waits for an approval).
 * - `subtitle` — what it is FOR. Optional, and bounded by `max-w-prose`,
 *   since the reason for a surface is prose and prose has a measure.
 * - `actions` — the controls that act on the whole surface. Right-aligned,
 *   and they wrap under the title on a narrow screen rather than crushing
 *   it (measured at 390px, where three controls plus a title do not fit).
 */

import type { ReactNode } from "react";
import { HEADING_SUBTITLE, HEADING_TITLE } from "@/components/headingScale";

export interface PageHeaderProps {
  /** What this surface is. Required — a surface without a name is a bug. */
  title: ReactNode;
  /** What it is for. One sentence; the component bounds the measure. */
  subtitle?: ReactNode;
  /** Whole-surface controls, right-aligned, wrapping under on mobile. */
  actions?: ReactNode;
  /** A count or status that belongs beside the title rather than under it. */
  meta?: ReactNode;
  /** Extra classes on the outer element. Never a `max-w-` or a text size. */
  className?: string;
  /** Wrap a long title, and do not cut it. For a title that the reader must see whole. */
  wrapTitle?: boolean;
  /** Marks on the outer element, for a reader of the page such as the author check of the Studio kit. */
  marks?: Readonly<Record<`data-${string}`, string>>;
  /** Marks on the heading element itself. A mark on a child of it would count as a second heading. */
  titleMarks?: Readonly<Record<`data-${string}`, string>>;
}

export function PageHeader({
  title,
  subtitle,
  actions,
  meta,
  className = "",
  wrapTitle = false,
  marks,
  titleMarks,
}: PageHeaderProps) {
  return (
    <header
      {...marks}
      // `flex-wrap` and `items-start`: at 390px the actions drop under the
      // title instead of compressing each label onto two lines. Measured.
      className={`mb-3 flex flex-wrap items-start justify-between gap-x-3 gap-y-2 ${className}`}
    >
      <div className="min-w-0">
        <div className="flex items-baseline gap-2">
          <h2 {...titleMarks} className={`${wrapTitle ? "min-w-0 break-words [overflow-wrap:anywhere]" : "truncate"} ${HEADING_TITLE}`}>{title}</h2>
          {meta ? (
            <span className="shrink-0 text-xs text-muted-foreground">{meta}</span>
          ) : null}
        </div>
        {subtitle ? (
          <p className={HEADING_SUBTITLE}>{subtitle}</p>
        ) : null}
      </div>
      {actions ? (
        <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div>
      ) : null}
    </header>
  );
}

export default PageHeader;
