"use client";

/**
 * The report section `milestones` (WS-39 EM-13a, `projects_reports.md` §6.9):
 * the answer, the plan, what holds it up, what changed, where the effort went.
 *
 * ⚠️ **It draws the server's words and decides nothing.** The answer, each
 * state, each date and each note come from `analytics_milestones.py`, and the
 * email, the download and the chat print the same strings. The one thing that
 * this file works out is a place on the axis (`milestoneLanes.ts`).
 *
 * The colour of a state comes from `lib/statusAccent.ts`, and its word always
 * stands beside it. A milestone in the plan and a task open from the name.
 */
import { useContext, useId } from "react";

import { ControlLink } from "@/components/ControlLink";
import Icon from "@/components/Icon";
import ProgressBar from "@/components/ui/ProgressBar";
import { MILESTONE_PARTS } from "@/lib/reportEmail";
import { milestoneStateAccent } from "@/lib/statusAccent";

import type { MilestoneReport } from "../lib/api";
import { taskDeepLink } from "../lib/card";
import { type LaneMark, monthBoxes, type PlanAxis, planAxis } from "../lib/milestoneLanes";
import { progressPercent } from "../lib/planView";
import { Bar, OpenTaskContext, usePanelTable } from "./AnalyticsPanels";
import { MilestoneName } from "./MilestoneHeading";
import { MilestoneStateChip } from "./MilestoneState";

type Row = MilestoneReport["milestones"][number];

/** The colour of a note is the colour of the state that the task causes. */
const NOTE_TONE: Record<string, string> = {
  late: milestoneStateAccent("late").text,
  after: milestoneStateAccent("at_risk").text,
  none: "text-muted-foreground",
};

/** Open a task in place where the page can, else on its own page. */
function useOpen(): (id: string) => void {
  const open = useContext(OpenTaskContext);
  return open ?? ((id) => window.location.assign(taskDeepLink({ id })));
}

function Part({
  title,
  aside,
  hint,
  children,
}: {
  title: string;
  aside?: React.ReactNode;
  hint?: string;
  children: React.ReactNode;
}) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="min-w-0">
      <header className="mb-2 flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <h4 id={id} className="text-sm font-semibold text-foreground">
            {title}
          </h4>
          {hint ? <p className="mt-0.5 text-xs text-muted-foreground">{hint}</p> : null}
        </div>
        {aside}
      </header>
      {children}
    </section>
  );
}

/** The lines of the server under a part: what is cut, and what is hidden. */
function Lines({ lines }: { lines: readonly string[] }) {
  return lines.map((line) => (
    <p key={line} className="mt-2 text-xs text-muted-foreground">
      {line}
    </p>
  ));
}

function Lane({ row, axis }: { row: Row; axis: PlanAxis }) {
  const mark: LaneMark | null = axis.marks[row.id] ?? null;
  const accent = milestoneStateAccent(row.state?.code);
  const from = mark ? Math.min(mark.at, mark.first ?? mark.at) : 0;
  const to = mark ? Math.max(mark.at, mark.first ?? mark.at) : 0;
  return (
    <div className="relative h-9 min-w-0 @xl:h-auto @xl:self-stretch">
      {axis.months.map((m) => (
        <span
          key={m.key}
          className="absolute inset-y-0 w-px bg-border/60"
          style={{ left: `${m.at}%` }}
          aria-hidden
        />
      ))}
      <span
        className="absolute inset-y-0 w-0.5 -translate-x-1/2 bg-primary/60"
        style={{ left: `${axis.today}%` }}
        data-today
        aria-hidden
      />
      {mark ? (
        <>
          {mark.first !== null ? (
            <>
              <span
                className={`absolute top-1/2 h-0.5 -translate-y-1/2 ${accent.dot} opacity-60`}
                style={{ left: `${from}%`, width: `${to - from}%` }}
                aria-hidden
              />
              <span
                className="absolute top-1/2 -translate-x-1/2 -translate-y-1/2"
                style={{ left: `${mark.first}%` }}
                title={`First date: ${row.first_words}`}
                data-first
              >
                <Icon
                  name="Diamond"
                  size={14}
                  className="block fill-card text-muted-foreground [stroke-dasharray:3_4]"
                  aria-hidden
                />
              </span>
            </>
          ) : null}
          <span
            className="absolute top-1/2 -translate-x-1/2 -translate-y-1/2"
            style={{ left: `${mark.at}%` }}
            data-mark
          >
            <Icon name="Diamond" size={16} className={`block fill-card ${accent.text}`} aria-hidden />
          </span>
          <span
            className="absolute top-1/2 -translate-y-1/2 rounded bg-card px-1 text-xs whitespace-nowrap tabular-nums text-foreground"
            style={
              mark.side === "right"
                ? { left: `calc(${to}% + 10px)` }
                : { right: `calc(${100 - from}% + 10px)` }
            }
          >
            {row.due_words}
            {row.first_words ? <span className="sr-only">, first {row.first_words}</span> : null}
          </span>
        </>
      ) : (
        <span className="absolute top-1/2 left-0 -translate-y-1/2 rounded bg-card px-1 text-xs text-muted-foreground">
          {row.due_words}
        </span>
      )}
    </div>
  );
}

/** One row for each milestone, on one date axis. A narrow pane stacks the row. */
const LANE_GRID =
  "@xl:grid @xl:grid-cols-[minmax(0,11rem)_minmax(0,1fr)_7rem] @xl:gap-x-4";

function Plan({ data, onOpen }: { data: MilestoneReport; onOpen: (id: string) => void }) {
  const table = usePanelTable();
  const axis = planAxis(data.milestones, data.today ?? "");
  const moved = data.milestones.some((m) => m.first_on);
  return (
    <Part title={MILESTONE_PARTS.plan} aside={table.button}>
      {data.milestones.length > 0 ? (
        <>
          <div className={`border-b border-border ${LANE_GRID}`} aria-hidden>
            <div className="relative h-9 text-xs text-muted-foreground @xl:col-start-2">
              <span
                className={`absolute top-0 font-medium text-foreground ${
                  axis.today < 8 ? "" : axis.today > 92 ? "-translate-x-full" : "-translate-x-1/2"
                }`}
                style={{ left: `${axis.today}%` }}
              >
                Today
              </span>
              {/* A name that does not fit in its box wraps to a second line, and
                  the box shows one line. So a long name is left out whole. The
                  last two names share a box: the last one starts at its month,
                  and it moves left when the chart ends before the name does. */}
              {monthBoxes(axis.months).map((box) => (
                <span
                  key={box.names[0].key}
                  className="absolute bottom-1 flex h-4 flex-wrap overflow-hidden"
                  style={{ left: `${box.at}%`, width: `${box.room}%` }}
                  data-month
                >
                  <span className="h-4 w-px" />
                  {box.names.map((name, i) => (
                    <span
                      key={name.key}
                      className={`whitespace-nowrap ${i === 0 ? "pr-1" : "ml-auto"}`}
                      style={i === 0 ? undefined : { minWidth: `${name.share}%` }}
                    >
                      {name.label}
                    </span>
                  ))}
                </span>
              ))}
            </div>
          </div>
          <ul>
            {data.milestones.map((row) => (
              <li
                key={row.id}
                className={`relative border-b border-border py-2 @xl:items-center @xl:py-0 ${LANE_GRID}`}
              >
                <div className="min-w-0 pr-24 @xl:py-2 @xl:pr-0">
                  <MilestoneName
                    head={row}
                    onOpen={onOpen}
                    className="block text-sm font-medium text-foreground"
                  />
                  <div className="mt-1 flex">
                    <MilestoneStateChip state={row.state} />
                  </div>
                </div>
                <Lane row={row} axis={axis} />
                <div className="absolute top-2 right-0 w-20 text-right @xl:static @xl:w-auto">
                  <p className="mb-1 text-xs text-muted-foreground tabular-nums" title={row.progress}>
                    {row.tasks > 0 ? `${row.done} of ${row.tasks} done` : "No tasks"}
                  </p>
                  {row.tasks > 0 ? (
                    <ProgressBar
                      percent={progressPercent({ slices: { done: row.done, total: row.tasks } })}
                      label={`Progress of ${row.title}`}
                      valueText={row.progress}
                      size="sm"
                      caption={false}
                    />
                  ) : null}
                </div>
              </li>
            ))}
          </ul>
          {moved ? (
            <p className="mt-2 flex items-center gap-1.5 text-xs text-muted-foreground">
              <Icon name="Diamond" size={14} className="[stroke-dasharray:3_4]" aria-hidden />
              The first date, before it moved
            </p>
          ) : null}
        </>
      ) : null}
      <Lines lines={data.lines} />
      {table.region}
    </Part>
  );
}

function HoldsUp({ data, onOpen }: { data: MilestoneReport; onOpen: (id: string) => void }) {
  return (
    <Part title={MILESTONE_PARTS.holds} hint="Open tasks behind the late and at-risk milestones">
      <ul className={data.holds_up.rows.length > 0 ? "border-t border-border" : undefined}>
        {data.holds_up.rows.map((task) => (
          <li key={task.id} className="flex items-center gap-3 border-b border-border py-2">
            <div className="min-w-0 flex-1">
              <ControlLink
                href={taskDeepLink({ id: task.id })}
                onActivate={() => onOpen(task.id)}
                className="block text-sm font-medium break-words text-foreground hover:underline"
              >
                {task.title}
              </ControlLink>
              <p className="text-xs break-words text-muted-foreground">
                {task.milestone_words} · {task.owner}
              </p>
            </div>
            <span
              className={`max-w-[45%] shrink-0 text-right text-xs font-medium tabular-nums ${NOTE_TONE[task.tone] ?? NOTE_TONE.none}`}
            >
              {task.note}
            </span>
          </li>
        ))}
      </ul>
      <Lines lines={data.holds_up.lines} />
    </Part>
  );
}

function Changed({ data }: { data: MilestoneReport }) {
  return (
    <Part title={MILESTONE_PARTS.changed} hint={data.period}>
      <ul className={data.changed.rows.length > 0 ? "border-t border-border" : undefined}>
        {data.changed.rows.map((c) => (
          <li
            key={`${c.kind}:${c.milestone_id}`}
            className="flex items-center gap-3 border-b border-border py-2"
          >
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium break-words text-foreground">
                {c.title} {c.text}
              </p>
              {c.detail ? <p className="text-xs text-muted-foreground">{c.detail}</p> : null}
            </div>
            {c.span ? (
              <span className="shrink-0 text-xs text-foreground tabular-nums">{c.span}</span>
            ) : null}
          </li>
        ))}
      </ul>
      <Lines lines={data.changed.lines} />
    </Part>
  );
}

function Effort({ data }: { data: MilestoneReport }) {
  const { effort } = data;
  return (
    <Part title={MILESTONE_PARTS.effort} hint={effort.line}>
      <ul className="space-y-2">
        {effort.rows.map((e) => (
          <li
            key={e.milestone_id ?? e.kind}
            className="grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)_1.5rem] items-center gap-2 text-xs"
          >
            <span
              className={`break-words ${e.kind === "milestone" ? "text-foreground" : "text-muted-foreground"}`}
            >
              {e.title}
            </span>
            <Bar
              segments={[
                {
                  key: e.kind,
                  value: e.count,
                  dot: e.kind === "none" ? milestoneStateAccent(null).dot : "bg-primary",
                  label: e.title,
                },
              ]}
              total={effort.total}
            />
            <span className="text-right font-medium text-foreground tabular-nums">{e.count}</span>
          </li>
        ))}
      </ul>
      <Lines lines={effort.lines} />
    </Part>
  );
}

export function MilestoneReportPanel({ data }: { data: MilestoneReport }) {
  const onOpen = useOpen();
  return (
    <div className="@container space-y-6 pb-2">
      <div>
        <p className="text-xl leading-snug font-semibold text-balance break-words text-foreground">
          {data.answer}
        </p>
        <p className="mt-1 text-sm break-words text-muted-foreground">{data.summary}</p>
      </div>
      <Plan data={data} onOpen={onOpen} />
      <HoldsUp data={data} onOpen={onOpen} />
      <div className="grid gap-6 @xl:grid-cols-2">
        <Changed data={data} />
        <Effort data={data} />
      </div>
    </div>
  );
}
