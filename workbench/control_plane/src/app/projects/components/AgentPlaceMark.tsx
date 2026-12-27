"use client";

/** One machine: its mark and its name (FORGE-W5). The mark follows `detail`. */

import Icon from "@/components/Icon";

import { type PickPlace, isCloudPlace } from "../lib/agentBlock";

/** The icon of a machine, from the first word of its detail (§11.4). */
export function placeIcon(detail?: string | null): string {
  const word = (detail ?? "").split(",")[0].trim().toLowerCase();
  if (word === "server") return "Server";
  if (word === "cloud") return "Cloud";
  if (word === "computer") return "Monitor";
  return "Code";
}

export function PlaceMark({ place }: { place: PickPlace }) {
  return (
    <span className="inline-flex min-w-0 items-center gap-2 text-foreground" data-agent-place-name="">
      <Icon name={isCloudPlace(place) ? "Cloud" : placeIcon(place.detail)} size={14} className="shrink-0" aria-hidden />
      <span className="min-w-0 truncate">{place.name}</span>
    </span>
  );
}
