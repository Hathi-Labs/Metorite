"use client";

/**
 * States and countries on the Map layout (CRX rung 11f, task 6245, `crm_complete.md` §18).
 *
 * **The interaction.** The member presses "States and countries" on the map. Each region fills by
 * the count of its records: countries at world zoom, the states of India at India zoom. The list
 * beside the map names each region with its count. A press on a region, on the map or in the list,
 * opens the list of its records with `place.state` or `place.country`, under the same filters.
 *
 * The list is the keyboard version of the map (rule 9). This file holds the read and the list, so
 * `MapLayout.tsx` only switches them on.
 */

import { useEffect, useState } from "react";

import Button from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Skeleton";

import type { MapIo } from "../lib/mapIo";
import { REGION_WORDS, regionsOf, type RegionFilter, type RegionRow, type RegionView } from "../lib/mapRegions";

export type RegionLoad = { state: "off" } | { state: "loading" } | { state: "failed" } | { state: "ready"; view: RegionView };

/** The regions of the list, read while `on`. A newer read stops an older one. */
export function useRegions(io: MapIo, on: boolean, filters: string, reload: number): { load: RegionLoad; retry: () => void } {
  const [load, setLoad] = useState<RegionLoad>({ state: "off" });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!on || !io.regions) {
      setLoad({ state: "off" });
      return;
    }
    const controller = new AbortController();
    setLoad((was) => (was.state === "ready" ? was : { state: "loading" }));
    void Promise.all([io.regions(controller.signal), io.states().catch(() => "")]).then(
      ([answer, outlines]) => !controller.signal.aborted && setLoad({ state: "ready", view: regionsOf(answer, outlines) }),
      () => !controller.signal.aborted && setLoad({ state: "failed" }),
    );
    return () => controller.abort();
  }, [io, on, filters, reload, attempt]);
  return { load, retry: () => setAttempt((n) => n + 1) };
}

function Rows({ rows, title, onPick }: { rows: RegionRow[]; title: string; onPick: (filter: RegionFilter) => void }) {
  if (rows.length === 0) return null;
  return (
    <li>
      <h3 className="px-3 pb-1 pt-2 text-xs font-semibold text-muted-foreground">{title}</h3>
      <ul className="divide-y divide-border">
        {rows.map((r) => (
          <li key={r.key}>
            <button
              type="button"
              className="cc-control flex w-full items-center gap-2 px-3 py-2 text-left"
              onClick={() => onPick(r.filter)}
              aria-label={REGION_WORDS.open(r.name, r.count)}
              title={r.drawn ? undefined : REGION_WORDS.noOutline}
            >
              <span className="min-w-0 flex-1 truncate text-xs font-medium text-foreground">{r.name}</span>
              <span className="shrink-0 text-xs tabular-nums text-muted-foreground">{r.count.toLocaleString("en-IN")}</span>
            </button>
          </li>
        ))}
      </ul>
    </li>
  );
}

/** The list of the regions beside the map, in the place of the records in view. */
export function RegionList({
  load,
  onPick,
  onRetry,
  mobile = false,
}: {
  load: RegionLoad;
  onPick: (filter: RegionFilter) => void;
  onRetry: () => void;
  /** On a phone the sheet names the list, so its own heading is for a screen reader only. */
  mobile?: boolean;
}) {
  const rows = load.state === "ready" ? load.view.rows : [];
  return (
    <aside aria-label={REGION_WORDS.heading} data-testid="map-regions" className="flex min-h-0 flex-1 flex-col border-border bg-card">
      <h2 className={mobile ? "sr-only" : "border-b border-border px-3 py-2 text-xs font-semibold text-foreground"}>{REGION_WORDS.heading}</h2>
      <ul className="min-h-0 flex-1 overflow-y-auto pb-2">
        {load.state === "loading" || load.state === "off" ? (
          <li className="px-3 py-4">
            <Skeleton className="h-4 w-40" />
          </li>
        ) : load.state === "failed" ? (
          <li className="space-y-2 px-3 py-3 text-xs" role="alert">
            <p className="text-foreground">{REGION_WORDS.failed}</p>
            <Button size="sm" variant="secondary" onClick={onRetry}>
              Try again
            </Button>
          </li>
        ) : rows.length === 0 ? (
          <li className="px-3 py-4 text-xs text-muted-foreground">{REGION_WORDS.none}</li>
        ) : (
          <>
            <Rows rows={rows.filter((r) => r.kind === "state")} title={REGION_WORDS.states} onPick={onPick} />
            <Rows rows={rows.filter((r) => r.kind === "country")} title={REGION_WORDS.countries} onPick={onPick} />
            {load.state === "ready" && load.view.unlisted > 0 ? (
              <li className="px-3 pt-2 text-xs text-muted-foreground" data-testid="map-regions-unlisted">
                {REGION_WORDS.unlisted(load.view.unlisted)}
              </li>
            ) : null}
          </>
        )}
      </ul>
    </aside>
  );
}
