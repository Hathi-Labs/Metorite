"use client";

/**
 * The report section `all_projects` (WS-39 EM-13b, `projects_reports.md` §6.10):
 * the answer, then one lane for each project on one date axis, the worst first.
 *
 * ⚠️ **It draws the server's words and decides nothing.** The answer, the state
 * and the sentence of each project come from `analytics_all_projects.py`, and the
 * email, the download and the chat print the same strings.
 *
 * A lane has one diamond for each milestone with a date. The colour of a diamond
 * comes from `lib/statusAccent.ts`. Its name, its state and its date are the name
 * of the link, and the sentence under the project says the state in words.
 */
import { createContext, useContext } from "react";

import { ControlLink } from "@/components/ControlLink";
import Icon from "@/components/Icon";
import ProgressBar from "@/components/ui/ProgressBar";
import { projectHref } from "@/lib/entityIndex";
import { ALL_PROJECTS_PART } from "@/lib/reportEmail";
import { milestoneStateAccent } from "@/lib/statusAccent";

import type { AllProjectsReport } from "../lib/api";
import { taskDeepLink } from "../lib/card";
import { type PlanAxis, planAxis } from "../lib/milestoneLanes";
import { progressPercent } from "../lib/planView";
import { usePanelTable } from "./AnalyticsPanels";
import { Lines, useOpen } from "./MilestoneReportPanel";
import { MilestoneStateChip } from "./MilestoneState";
import { PlanAxisHead, PlanAxisLines } from "./PlanAxis";

type Project = AllProjectsReport["projects"][number];

/** Open a project in place. `null` opens it on its own page. */
export const OpenProjectContext = createContext<((projectId: string) => void) | null>(null);

/** One row for each project. A narrow pane stacks the row. */
const LANE_GRID =
  "@2xl:grid @2xl:grid-cols-[minmax(0,17rem)_minmax(0,1fr)_7rem] @2xl:gap-x-4";

function Lane({
  project,
  axis,
  onOpen,
}: {
  project: Project;
  axis: PlanAxis;
  onOpen: (id: string) => void;
}) {
  return (
    <div className="relative h-9 min-w-0 @2xl:h-auto @2xl:self-stretch">
      <PlanAxisLines axis={axis} />
      {project.milestones.map((m) => {
        const mark = axis.marks[m.id];
        if (!mark) return null;
        const name = [m.title, m.state?.word, m.due_words].filter(Boolean).join(" · ");
        return (
          <ControlLink
            key={m.id}
            href={taskDeepLink({ id: m.id })}
            onActivate={() => onOpen(m.id)}
            className="absolute top-1/2 flex size-6 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded hover:z-10 focus-visible:z-10"
            style={{ left: `${mark.at}%` }}
            aria-label={name}
            title={name}
            data-mark
          >
            <Icon
              name="Diamond"
              size={16}
              className={`block fill-card ${milestoneStateAccent(m.state?.code).text}`}
              aria-hidden
            />
          </ControlLink>
        );
      })}
      {project.milestones.length === 0 ? (
        <span className="absolute top-1/2 left-0 -translate-y-1/2 rounded bg-card px-1 text-xs text-muted-foreground">
          No date
        </span>
      ) : null}
    </div>
  );
}

export function AllProjectsPanel({ data }: { data: AllProjectsReport }) {
  const table = usePanelTable();
  const onOpen = useOpen();
  const openProject = useContext(OpenProjectContext);
  const axis = planAxis(
    data.projects.flatMap((p) => p.milestones.map((m) => ({ ...m, first_on: null }))),
    data.today ?? "",
  );
  return (
    <section
      aria-label={ALL_PROJECTS_PART}
      className="@container rounded-lg border border-border bg-card p-4"
    >
      <header className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <p className="text-xl leading-snug font-semibold text-balance break-words text-foreground">
            {data.answer}
          </p>
          {data.summary ? (
            <p className="mt-1 text-sm break-words text-muted-foreground">{data.summary}</p>
          ) : null}
        </div>
        {data.projects.length > 0 ? table.button : null}
      </header>
      {data.projects.length > 0 ? (
        <>
          <div className={`mt-3 border-b border-border ${LANE_GRID}`} aria-hidden>
            <PlanAxisHead axis={axis} column="@2xl:col-start-2" />
          </div>
          <ul>
            {data.projects.map((p) => (
              <li
                key={p.id}
                className={`relative border-b border-border py-2 @2xl:items-center @2xl:py-0 ${LANE_GRID}`}
              >
                <div className="min-w-0 @2xl:py-2">
                  <div className="flex items-start gap-2 pr-24 @2xl:pr-0">
                    <ControlLink
                      href={projectHref(p.id)}
                      onActivate={() =>
                        openProject ? openProject(p.id) : window.location.assign(projectHref(p.id))
                      }
                      className="min-w-0 text-sm font-medium break-words text-foreground hover:underline"
                    >
                      {p.name}
                    </ControlLink>
                    <MilestoneStateChip state={p.state} />
                  </div>
                  <p className="mt-0.5 text-xs break-words text-muted-foreground">{p.answer}</p>
                </div>
                <Lane project={p} axis={axis} onOpen={onOpen} />
                <div className="absolute top-2 right-0 w-20 text-right @2xl:static @2xl:w-auto">
                  <p className="mb-1 text-xs text-muted-foreground tabular-nums" title={p.progress}>
                    {p.met} of {p.total} met
                  </p>
                  <ProgressBar
                    percent={progressPercent({ slices: { done: p.met, total: p.total } })}
                    label={`Milestones of ${p.name}`}
                    valueText={p.progress}
                    size="sm"
                    caption={false}
                  />
                </div>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      <Lines lines={data.lines} />
      {table.region}
    </section>
  );
}
