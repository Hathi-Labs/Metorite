"use client";

/**
 * The machine of a start, and the list that changes it (FORGE-W5, moved out of
 * `AgentAskLine.tsx` by FORGE-9a). The task panel and the "Ask an agent"
 * dialog draw the same two parts, so a machine reads the same in both.
 */

import Link from "next/link";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";

import { type PickPlace, isCloudPlace, pickKey, placeGroups } from "../lib/agentBlock";
import { BLOCK_COPY } from "../lib/agentBlockCopy";
import { ADD_PLACE_HREF } from "../lib/askAgent";
import { PlaceMark } from "./AgentPlaceMark";

/** The machine, when it starts, and "Change" when there is another one. */
export function PlaceLine({
  place,
  places,
  picking,
  onToggle,
  disabled,
}: {
  place: PickPlace;
  places: readonly PickPlace[];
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
          aria-label={BLOCK_COPY.changeMachine}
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
 * each group has one heading (`metorite_forge.md` §19.2). CLD-3b: with
 * `addPlace`, the last row links to the place where a member adds one.
 */
export function PlaceList({
  places,
  placeId,
  onPick,
  addPlace = false,
}: {
  places: readonly PickPlace[];
  /** The key of the row that is on (`pickKey`). */
  placeId: string;
  onPick: (key: string) => void;
  addPlace?: boolean;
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
              key={pickKey(p)}
              variant="ghost"
              size="none"
              layout="flex items-center"
              selected={pickKey(p) === placeId}
              className="w-full gap-2 px-2 py-2 text-left"
              onClick={(e) => {
                // The list closes, so the focus goes back to the button that opened it.
                e.currentTarget.closest("[data-agent-block], [data-quick-ask]")?.querySelector<HTMLElement>("[data-agent-change-place]")?.focus();
                onPick(pickKey(p));
              }}
            >
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm text-foreground">{p.name}</span>
                {p.detail ? <span className="block truncate text-xs text-muted-foreground">{p.detail}</span> : null}
              </span>
              <span className={`shrink-0 text-xs ${p.starts === "now" && !(!isCloudPlace(p) && p.unsure) ? "text-success" : "text-muted-foreground"}`}>
                {p.startsText}
              </span>
            </Button>
          ))}
        </div>
      ))}
      {addPlace ? (
        <Link
          href={ADD_PLACE_HREF}
          className="cc-link flex items-center gap-2 px-2 py-2 text-sm text-primary hover:underline"
          data-agent-add-place=""
        >
          <Icon name="Plus" size={14} className="shrink-0" aria-hidden />
          {BLOCK_COPY.addPlace}
        </Link>
      ) : null}
    </div>
  );
}
