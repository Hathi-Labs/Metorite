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
 * Fence: `components/appHome/appHome.test.tsx`.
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
}

export function CardTile({ href, title, line, icon, detail }: CardTileProps) {
  return (
    <Link
      href={href}
      data-card-tile=""
      className="cc-link flex min-w-0 flex-col gap-1.5 rounded-xl border border-border bg-card p-3 hover:border-primary/40 hover:bg-muted/40 tech-transition glass:rounded-[10px] glass:border-transparent glass:bg-secondary"
    >
      <span className="flex min-w-0 items-center gap-2">
        {icon ? <Icon name={icon} size={16} className="shrink-0 text-muted-foreground" aria-hidden /> : null}
        <span className="min-w-0 truncate text-sm font-medium text-foreground">{title}</span>
      </span>
      {line ? <span className="min-w-0 break-words text-xs text-muted-foreground">{line}</span> : null}
      {detail ? <span className="block min-w-0">{detail}</span> : null}
    </Link>
  );
}

export default CardTile;
