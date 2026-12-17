"use client";

/**
 * The tiles of the results of a finished session (FORGE-W5,
 * `metorite_forge.md` §11.6). One tile for each file and each link that was
 * added to the task while the session ran.
 *
 * A pull request tile shows its title, "Pull request 4310", and its state in
 * words (`prStateWords`), with the colour of `statusAccent.ts`. A file tile
 * opens in the app viewer (`AttachmentViewer`), and the viewer offers the
 * download when it cannot show the file.
 */

import { useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";

import { MAX_TILES, type ResultTile, type ResultTone } from "../lib/agentBlock";
import { BLOCK_COPY } from "../lib/agentBlockCopy";
import type { AttachmentRow } from "../lib/api";
import AttachmentViewer from "./AttachmentViewer";

const TONE_CLASS: Record<ResultTone, string> = {
  success: "text-success",
  danger: "text-destructive",
  warning: "text-warning",
  muted: "text-muted-foreground",
};

const TILE =
  "flex min-w-0 items-stretch overflow-hidden rounded-md border border-border bg-background text-left transition-colors hover:bg-muted focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary";

function TileBody({ tile }: { tile: ResultTile }) {
  return (
    <>
      <span
        className="flex w-12 shrink-0 items-center justify-center border-r border-border bg-muted text-primary @md:w-14"
        aria-hidden
      >
        <Icon name={tile.icon} size={20} />
      </span>
      <span className="min-w-0 flex-1 px-2.5 py-2">
        <span className="block truncate text-xs font-medium text-foreground" title={tile.title}>
          {tile.title}
        </span>
        <span className="block truncate text-[11px] text-muted-foreground">{tile.meta}</span>
        {tile.note ? (
          <span className={`block truncate text-[11px] ${TONE_CLASS[tile.tone]}`} data-result-note="">
            {tile.note}
          </span>
        ) : null}
      </span>
    </>
  );
}

export function AgentResultTiles({ tiles }: { tiles: readonly ResultTile[] }) {
  const [viewing, setViewing] = useState<AttachmentRow | null>(null);
  if (tiles.length === 0) return null;
  const shown = tiles.slice(0, MAX_TILES);
  const spare = tiles.length - shown.length;
  return (
    <div data-agent-results="" aria-label={BLOCK_COPY.results} role="group">
      <ul className="grid grid-cols-1 gap-2 @md:grid-cols-2 @2xl:grid-cols-3">
        {shown.map((tile) => (
          <li key={tile.key} className="min-w-0" data-result-tile={tile.type}>
            {tile.file ? (
              <Button
                variant="text"
                size="none"
                layout="flex items-stretch"
                className={`${TILE} w-full`}
                onClick={() => setViewing(tile.file as AttachmentRow)}
              >
                <TileBody tile={tile} />
              </Button>
            ) : tile.href ? (
              <a href={tile.href} target="_blank" rel="noopener noreferrer" className={`${TILE} w-full`}>
                <TileBody tile={tile} />
              </a>
            ) : (
              <div className={`${TILE} w-full hover:bg-background`}>
                <TileBody tile={tile} />
              </div>
            )}
          </li>
        ))}
      </ul>
      {spare > 0 ? <p className="mt-1.5 text-xs text-muted-foreground">{BLOCK_COPY.moreInFiles(spare)}</p> : null}
      <AttachmentViewer file={viewing} onClose={() => setViewing(null)} />
    </div>
  );
}
