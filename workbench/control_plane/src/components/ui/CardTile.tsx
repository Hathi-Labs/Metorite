"use client";

/**
 * CardTile — the ONE card tile that opens a place (AH-1,
 * `navigation_shell.md` §4.6.2, the Places region).
 *
 * A tile is one link: an icon, a name, one line of state, and an optional
 * detail that the app draws (a bar of tasks by state, for example). The whole
 * tile opens the place. The tile computes nothing. It draws what the caller
 * read.
 *
 * LOOK-2 (task 3362) builds the card list on this tile, and the Studio
 * renderer wraps it. Do not add a second card tile.
 *
 * `shape="row"` (AROH-10g, `aroh_look.md` §8.4) draws the same tile as one
 * row: the glyph on a tinted tile, the name over the line, and a chevron at
 * the end. The Settings area of an Aroh build uses it. The default shape is
 * as before, so a caller that passes no `shape` gets the same markup.
 *
 * Fences: `components/appHome/appHome.test.tsx` and
 * `lib/shell/settingsArea.test.ts` (the row shape).
 */
import Link from "next/link";
import type { ReactNode } from "react";

import Icon from "@/components/Icon";

export interface CardTileProps {
  /** Where the tile goes. */
  href: string;
  /** The name of the place. */
  title: string;
  /** The state of the place, in one line. */
  line?: string;
  /** A Lucide name for the glyph beside the name. */
  icon?: string;
  /** A small part that the app draws under the line. */
  detail?: ReactNode;
  /** `row` draws the tile as one row with a chevron. Default `stack`. */
  shape?: "stack" | "row";
}

/** The surface of the tile, one spelling for both shapes. */
const TILE_SURFACE =
  "rounded-xl border border-border bg-card p-3 hover:border-primary/40 hover:bg-muted/40 tech-transition glass:rounded-[10px] glass:border-transparent glass:bg-secondary";

export function CardTile({ href, title, line, icon, detail, shape = "stack" }: CardTileProps) {
  if (shape === "row") {
    return (
      <Link href={href} data-card-tile="row" className={`cc-link flex min-w-0 items-center gap-3 ${TILE_SURFACE}`}>
        {icon ? (
          // The neutral icon tile of the Aroh look (aroh_look.md §3.1, decision
          // 20): the class of 10b sets the tile, the glyph colour and the
          // radius. No tint of the accent here. The class does nothing in a
          // Metorite build, and no Metorite screen uses the row shape.
          <span className="aroh-icon-tile h-9 w-9 shrink-0" aria-hidden>
            <Icon name={icon} size={18} weight="duotone" />
          </span>
        ) : null}
        <div className="flex min-w-0 flex-1 flex-col gap-0.5">
          <span className="min-w-0 truncate text-sm font-medium text-foreground">{title}</span>
          {line ? <span className="min-w-0 break-words text-xs text-muted-foreground">{line}</span> : null}
          {detail ? <div className="min-w-0">{detail}</div> : null}
        </div>
        <Icon name="ChevronRight" size={16} className="shrink-0 text-muted-foreground" aria-hidden />
      </Link>
    );
  }
  return (
    <Link href={href} data-card-tile="" className={`cc-link flex min-w-0 flex-col gap-1.5 ${TILE_SURFACE}`}>
      <span className="flex min-w-0 items-center gap-2">
        {icon ? <Icon name={icon} size={16} className="shrink-0 text-muted-foreground" aria-hidden /> : null}
        <span className="min-w-0 truncate text-sm font-medium text-foreground">{title}</span>
      </span>
      {line ? <span className="min-w-0 break-words text-xs text-muted-foreground">{line}</span> : null}
      {detail ? <div className="min-w-0">{detail}</div> : null}
    </Link>
  );
}

export default CardTile;
