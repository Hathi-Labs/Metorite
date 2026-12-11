"use client";

/**
 * The pinned funnels on the CRM Home (CRX 5e): one tile for each, four at most.
 *
 * Each tile reads `GET /crm/reports/funnel/v2` when it comes into view, one tile
 * after the other. So a tile shows the numbers of the Funnel screen of now. ⚠️ **This file computes
 * nothing.** `lib/funnel.ts` folds and words the answer, as for the screen.
 *
 * Interaction: a member opens the CRM Home and reads a pinned funnel. A press of
 * the tile opens the same funnel on the Reports tab, with each choice.
 */

import { useEffect, useRef, useState } from "react";

import { HomeOwn, RegionError } from "@/components/appHome/AppHomeFrame";
import { CardTile } from "@/components/ui/CardTile";
import { Skeleton } from "@/components/ui/Skeleton";
import { serialQueue } from "@/lib/artifactCompileClient";
import { useCachedResource } from "@/lib/useCachedResource";

import { CrmError, getFunnelV2 } from "../lib/api";
import { barPercent, funnelError, funnelRows, funnelTotals, noSourceNotice, percentText, type FunnelReportV2 } from "../lib/funnel";
import { choicesLine, goneText, pinnedFunnels, pipelineLine, savedFunnelHref, savedQuery, tileRows, type SavedFunnel } from "../lib/savedFunnels";
import { useSavedFunnels } from "../lib/useSavedViews";

export default function HomeFunnels({ zone, memberScope }: { zone: string; memberScope: string }) {
  const { funnels, error, refresh } = useSavedFunnels(true, true);
  const [inTurn] = useState(serialQueue);
  const pinned = pinnedFunnels(funnels);
  // Nothing while the list loads: a member with no pin must see no flash of a region.
  if (!funnels && !error) return null;
  if (!funnels) {
    return (
      <HomeOwn title="Saved funnels">
        <RegionError message="Could not load your saved funnels." retry={refresh} />
      </HomeOwn>
    );
  }
  if (pinned.length === 0) return null;
  return (
    <HomeOwn title="Saved funnels">
      <ul className="grid min-w-0 grid-cols-1 gap-3 @2xl:grid-cols-2" data-home-funnels="">
        {pinned.map((f) => (
          <li key={f.id} className="min-w-0">
            <FunnelTile funnel={f} zone={zone} memberScope={memberScope} inTurn={inTurn} />
          </li>
        ))}
      </ul>
    </HomeOwn>
  );
}

/** True once the element came near the view. With no observer, it is true at once. */
function useNearView<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [near, setNear] = useState(() => typeof IntersectionObserver === "undefined");
  useEffect(() => {
    const el = ref.current;
    if (near || !el) return;
    const io = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) setNear(true);
    }, { rootMargin: "100px" });
    io.observe(el);
    return () => io.disconnect();
  }, [near]);
  return { ref, near };
}

function FunnelTile({ funnel, zone, memberScope, inTurn }: { funnel: SavedFunnel; zone: string; memberScope: string; inTurn: ReturnType<typeof serialQueue> }) {
  const { ref, near } = useNearView<HTMLDivElement>();
  // A part that is gone makes the numbers of another question, or of none. An owner who left keeps records.
  const gone = goneText(funnel, "pipeline") ?? goneText(funnel, "source");
  const query = savedQuery(funnel.filters, zone);
  const read = useCachedResource<FunnelReportV2>(
    near && !gone ? `crm:funnel-tile:${memberScope}:${JSON.stringify(query)}` : null,
    () =>
      inTurn(() => getFunnelV2(query)).catch((e: unknown) => {
        const err = e instanceof CrmError ? e : null;
        throw new Error(funnelError(err?.status, err?.code, err?.message ?? ""));
      }),
  );
  return (
    <div ref={ref} className="h-full min-w-0 [&>a]:h-full" data-home-funnel={funnel.id}>
      {!read.data && read.error && !gone ? (
        <RegionError message={`${funnel.name}: ${read.error}`} retry={read.refresh} />
      ) : (
        <CardTile
          href={savedFunnelHref(funnel.id)}
          title={funnel.name}
          icon="Filter"
          line={[read.data && pipelineLine(read.data), choicesLine(funnel.filters)].filter(Boolean).join(" · ")}
          detail={<FunnelTileBody funnel={funnel} report={read.data ?? null} gone={gone} stale={Boolean(read.data && read.error)} />}
        />
      )}
    </div>
  );
}

/** The inside of one tile. It draws what the route sent, and sums nothing. */
export function FunnelTileBody({
  funnel,
  report,
  gone,
  stale = false,
}: {
  funnel: SavedFunnel;
  report: FunnelReportV2 | null;
  gone: string | null;
  /** The last read failed, and the numbers are from the one before. */
  stale?: boolean;
}) {
  const owner = goneText(funnel, "owner");
  const { range, basis } = funnel.filters;
  const empty = report ? (noSourceNotice(report) ?? (report.entered === 0 ? `No record entered this funnel${range === "all" ? "" : " in these dates"}.` : null)) : null;
  const { shown: rows, hidden } = tileRows(report ? funnelRows(report.steps) : []);
  const totals = report ? funnelTotals(report) : null;
  return (
    <div className="flex min-w-0 flex-col gap-2">
      {gone ? (
        <p role="status" className="break-words text-xs text-foreground">{gone} Open this funnel to do that.</p>
      ) : !report || !totals ? (
        <div role="status" aria-busy="true" aria-label={`Reading ${funnel.name}`} className="space-y-2">
          {Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="h-4 w-full" />)}
        </div>
      ) : empty ? (
        <p className="text-xs text-muted-foreground">{empty}</p>
      ) : (
        <>
          <ul className="space-y-1.5" data-home-funnel-steps="">
            {rows.map((step) => {
              const pct = percentText(basis === "start" ? step.percent_of_start : step.percent_of_previous);
              return (
                <li key={step.key} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.5fr)_5.5rem] items-center gap-2 text-xs">
                  <span className="truncate text-foreground" title={step.label}>{step.label}</span>
                  <span className="h-2 min-w-0 rounded-full bg-muted" aria-hidden>
                    <span className="block h-2 rounded-full bg-primary" style={{ width: `${barPercent(step, rows)}%` }} />
                  </span>
                  <span className="text-right tabular-nums">
                    <span className="font-semibold text-foreground">{step.reached}</span>
                    {pct ? <span className="ml-1 text-muted-foreground">{pct}</span> : null}
                  </span>
                </li>
              );
            })}
          </ul>
          {hidden > 0 ? (
            <p className="text-xs text-muted-foreground">
              Steps with no record, not shown: {hidden}
            </p>
          ) : null}
          <p className="text-xs text-muted-foreground">
            Won {totals.won} · Lost {totals.lost} · Still open {totals.open}
            {report.estimated > 0 ? ` · ${report.estimated} estimated` : ""}
          </p>
        </>
      )}
      {owner && !gone ? <p role="status" className="break-words text-xs text-foreground">{owner}</p> : null}
      {stale ? <p role="status" className="text-xs text-foreground">The last read failed. These are the numbers from before.</p> : null}
    </div>
  );
}
