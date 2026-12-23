"use client";

/**
 * The machine of a start, and the list that changes it (FORGE-W5, moved out of
 * `AgentAskLine.tsx` by FORGE-9a). The task panel and the "Ask an agent"
 * dialog draw the same two parts, so a machine reads the same in both.
 */

import Button from "@/components/ui/Button";

import { type BlockPlace, placeGroups } from "../lib/agentBlock";
import { BLOCK_COPY } from "../lib/agentBlockCopy";
import { PlaceMark } from "./AgentPlaceMark";

/** The machine, when it starts, and "Change" when there is another one. */
export function PlaceLine({
  place,
  places,
  picking,
  onToggle,
  disabled,
}: {
  place: BlockPlace;
  places: readonly BlockPlace[];
  picking: boolean;
  onToggle: () => void;
  disabled?: boolean;
}) {
  return (
    <>
      <PlaceMark place={place} />
      {place.startsText ? <span className="min-w-0">{place.startsText}</span> : null}
      {places.length > 1 ? (
        <Button
          className="ml-auto"
          variant="ghost"
          size="sm"
          data-agent-change-place=""
          aria-expanded={picking}
          disabled={disabled}
          onClick={onToggle}
        >
          {BLOCK_COPY.change}
        </Button>
      ) : null}
    </>
  );
}

/**
 * The list of machines. A press picks one. CLD-1: with groups from the server,
 * each group has one heading (`metorite_forge.md` §19.2).
 */
export function PlaceList({
  places,
  placeId,
  onPick,
}: {
  places: readonly BlockPlace[];
  placeId: string;
  onPick: (id: string) => void;
}) {
  return (
    <div role="group" aria-label={BLOCK_COPY.pickLabel} className="space-y-0.5 border-t border-border pt-2" data-agent-places="">
      {placeGroups(places).map(({ group, places: rows }) => (
        <div key={group ?? "all"} role={group ? "group" : undefined} aria-label={group ? BLOCK_COPY.groups[group] : undefined} className="space-y-0.5">
          {group ? (
            <p className="px-2 pt-1 text-xs font-medium text-muted-foreground" data-agent-place-group={group} aria-hidden>
              {BLOCK_COPY.groups[group]}
            </p>
          ) : null}
          {rows.map((p) => (
            <Button
              key={p.id}
              variant="ghost"
              size="none"
              layout="flex items-center"
              selected={p.id === placeId}
              className="w-full gap-2 px-2 py-2 text-left"
              onClick={() => onPick(p.id)}
            >
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm text-foreground">{p.name}</span>
                {p.detail ? <span className="block truncate text-xs text-muted-foreground">{p.detail}</span> : null}
              </span>
              <span className={`shrink-0 text-xs ${p.starts === "now" ? "text-success" : "text-muted-foreground"}`}>
                {p.startsText}
              </span>
            </Button>
          ))}
        </div>
      ))}
    </div>
  );
}
