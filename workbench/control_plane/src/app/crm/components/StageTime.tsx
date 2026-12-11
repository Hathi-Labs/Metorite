"use client";

/**
 * The time-in-stage card of the Reports tab (CRX 5b, task 6112). It shows only for
 * an org on `CRM_STAGE_TIME_ORGS` (`GET /crm/mode` says `stage_time`).
 *
 * Interaction: a member picks deals or leads, and sees how long records stay in
 * each stage. ⚠️ It computes nothing: the route gives each median, and
 * `../lib/stageTime.ts` the words.
 */

import { useState } from "react";
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import SelectButton from "@/components/ui/SelectButton";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { useCachedResource } from "@/lib/useCachedResource";
import { getStageTime } from "../lib/api";
import { useLeadPipelines } from "../lib/useCrmMode";
import {
  pastLimit,
  stagesShown,
  stageLimit,
  stageTimeLine,
  stageTimeOptions,
  stageTimeQuery,
  stageTimeWidths,
  type StageTimeBody,
} from "../lib/stageTime";
import { Block } from "./Reports";

export default function StageTime({ pipelineId }: { pipelineId: string | null }) {
  const { pipelines: leadPipelines } = useLeadPipelines(true);
  const [choice, setChoice] = useState("deals");
  const query = stageTimeQuery(choice, pipelineId);
  const res = useCachedResource<StageTimeBody>(`crm:stage-time:${query.entity}:${query.pipeline ?? ""}`, () =>
    getStageTime(query),
  );
  return (
    <Block
      title="Time in stage"
      blurb="The median time in each stage."
      method="The median of the stays that ended, with both days recorded. Imported and estimated times do not count. A stage shows a median from 5 stays."
    >
      <div className="mb-4">
        <SelectButton
          label="Show"
          value={choice}
          options={stageTimeOptions(leadPipelines)}
          defaultValue="deals"
          onChange={setChoice}
          widthClass="w-48"
        />
      </div>
      <StageTimeView body={res.data ?? null} failed={!res.data && res.error !== null} onRetry={res.refresh} />
    </Block>
  );
}

export function StageTimeView({
  body,
  failed = false,
  onRetry,
}: {
  body: StageTimeBody | null;
  failed?: boolean;
  onRetry?: () => void;
}) {
  if (failed) {
    return (
      <p role="alert" className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <Icon name="AlertTriangle" className="h-3.5 w-3.5 text-warning" />
        The time in stage did not load.
        <Button variant="secondary" size="sm" onClick={onRetry}>
          Try again
        </Button>
      </p>
    );
  }
  if (!body) return <SkeletonRows count={4} label="Reading the time in stage" />;
  if (body.reason) return <p className="text-xs text-muted-foreground">{body.reason}</p>;
  if (!body.stages.some((s) => s.median_days !== null)) {
    return (
      <p className="py-6 text-center text-xs text-muted-foreground">
        No stage has 5 recorded stays yet. A stay counts when a record leaves the stage.
      </p>
    );
  }
  const stages = stagesShown(body.stages);
  const widths = stageTimeWidths(stages);
  return (
    <ul className="space-y-3 sm:space-y-2">
      {stages.map((stage, i) => (
        <li key={stage.status_id} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 text-xs sm:grid-cols-[9rem_minmax(0,1fr)_13rem]">
          <span className="truncate text-foreground" title={stage.name}>
            {stage.name}
          </span>
          <span className="order-3 col-span-2 h-2 overflow-hidden rounded-full bg-secondary sm:order-none sm:col-span-1" aria-hidden>
            <span
              className={`block h-full rounded-full ${pastLimit(stage) ? "bg-warning" : "bg-primary"}`}
              style={{ width: `${widths[i]}%` }}
            />
          </span>
          <span className="text-right tabular-nums text-muted-foreground">
            <span className={stage.median_days === null ? "" : "text-foreground"}>{stageTimeLine(stage)}</span>
            {stageLimit(stage) && (
              <span className="block">
                {pastLimit(stage) && <Icon name="AlertTriangle" className="mr-1 inline-block h-3 w-3 align-[-1px] text-warning" />}
                {pastLimit(stage) ? `Over: ${stageLimit(stage).toLowerCase()}` : stageLimit(stage)}
              </span>
            )}
          </span>
        </li>
      ))}
    </ul>
  );
}
