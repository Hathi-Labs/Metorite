"use client";

/** One machine: its mark and its name (FORGE-W5). The mark follows `detail`. */

import Icon from "@/components/Icon";

import type { BlockPlace } from "../lib/agentBlock";

/** The icon of a machine, from the first word of its detail (§11.4). */
export function placeIcon(detail?: string | null): string {
  const word = (detail ?? "").split(",")[0].trim().toLowerCase();
  if (word === "server") return "Server";
  if (word === "cloud") return "Cloud";
  if (word === "computer") return "Monitor";
  return "Code";
}

export function PlaceMark({ place }: { place: Pick<BlockPlace, "name" | "detail"> }) {
  return (
    <span className="inline-flex min-w-0 items-center gap-1.5 text-foreground" data-agent-place-name="">
      <Icon name={placeIcon(place.detail)} size={13} className="shrink-0" aria-hidden />
      <span className="min-w-0 truncate">{place.name}</span>
    </span>
  );
}
