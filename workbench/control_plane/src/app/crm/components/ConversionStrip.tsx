"use client";

/**
 * The conversion strip above the Leads and Deals board (CRX 4e, task 6059).
 * The member turns it on in Board options. It reads the funnel route once, and
 * the read is cached under `crm:` so a write wakes it as it wakes its
 * neighbours. ⚠️ It computes nothing (`../lib/funnelStrip.ts`).
 *
 * Interaction: a member turns on "Conversion strip" and sees the steps of the
 * pipeline with the share that moved on between them, above the lanes.
 */

import Icon from "@/components/Icon";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { useCachedResource } from "@/lib/useCachedResource";
import { getFunnelV2 } from "../lib/api";
import { rangeDays } from "../lib/funnel";
import {
  STRIP_DAYS,
  stripCacheKey,
  stripCells,
  stripEmpty,
  stripQuery,
  type StripEntity,
} from "../lib/funnelStrip";

export default function ConversionStrip({
  entity,
  dealPipelineId,
}: {
  entity: StripEntity;
  dealPipelineId: string | null;
}) {
  const query = stripQuery(entity, dealPipelineId, rangeDays(String(STRIP_DAYS) as "90"));
  const res = useCachedResource(query ? stripCacheKey(query) : null, () => getFunnelV2(query!));
  if (!query) return null;
  const report = res.data;
  return (
    <section
      aria-label="Conversion"
      data-conversion-strip=""
      className="mx-4 mb-3 mt-1 rounded-xl border border-border bg-card p-3 sm:mx-6"
    >
      {!report ? (
        res.error ? (
          <p role="alert" className="flex items-center gap-2 text-xs text-muted-foreground">
            <Icon name="AlertTriangle" className="h-3.5 w-3.5 text-warning" />
            The conversion did not load.
          </p>
        ) : (
          <SkeletonRows count={1} label="Reading the conversion" />
        )
      ) : stripEmpty(report) ? (
        <p className="text-xs text-muted-foreground">
          No record entered in the last {STRIP_DAYS} days, so there is no conversion to show.
        </p>
      ) : (
        <>
          <ol className="flex flex-wrap items-stretch gap-x-2 gap-y-2">
            {stripCells(report, entity).map((cell) => (
              <li key={cell.key} className="flex min-w-0 items-center gap-2">
                {cell.gap && (
                  <span className="w-16 text-center text-[11px] leading-tight text-muted-foreground">
                    <span className="block text-xs font-semibold text-foreground">{cell.gap.percent}</span>
                    {cell.gap.words}
                  </span>
                )}
                <span className="min-w-0 max-w-xs rounded-lg border border-border bg-background px-3 py-1.5">
                  <span className="block break-words text-xs font-medium text-foreground">
                    {cell.label} · <span className="tabular-nums">{cell.reached}</span>
                  </span>
                  {cell.median && (
                    <span className="block text-[11px] text-muted-foreground">{cell.median}</span>
                  )}
                </span>
              </li>
            ))}
          </ol>
          <p className="mt-2 text-[11px] text-muted-foreground">
            Last {STRIP_DAYS} days, a day in {report.zone}.
          </p>
        </>
      )}
    </section>
  );
}
