"use client";

/**
 * The report section `date_moves` (WS-39 EM-13d, `projects_reports.md` §6.12):
 * the answer, how each planned date moved, then the facts of each move.
 *
 * ⚠️ **It draws the server's words and decides nothing.** The answer, each date,
 * each change and each fact come from `analytics_date_moves.py`, and the email,
 * the download and the chat print the same strings. `dateMovesChart.ts` works out
 * the places. No word here gives a cause.
 *
 * The picture needs width. A narrow pane and a phone get one lane for each
 * milestone on the date axis of the plan.
 */
import { DATE_MOVES_PARTS } from "@/lib/reportEmail";
import { milestoneStateAccent } from "@/lib/statusAccent";

import type { DateMovesReport } from "../lib/api";
import { trendDays, trendOf } from "../lib/dateMovesChart";
import { planAxis } from "../lib/milestoneLanes";
import { shortDate } from "../lib/outlook";
import { usePanelTable } from "./AnalyticsPanels";
import { MilestoneName } from "./MilestoneHeading";
import { Lane, Lines, Part, useOpen } from "./MilestoneReportPanel";
import { MilestoneStateChip } from "./MilestoneState";
import { PlanAxisHead } from "./PlanAxis";

const QUIET = "text-muted-foreground";

/** A date that held is gray. A date that moved has the colour of its state now, and
 *  a state with a gray colour gives the colour of the text. */
function tone(row: DateMovesReport["milestones"][number]): string {
  if (!row.moved) return "text-muted-foreground/50";
  const { text } = milestoneStateAccent(row.state?.code);
  return text === QUIET ? "text-foreground" : text;
}

function Trend({ data, onOpen }: { data: DateMovesReport; onOpen: (id: string) => void }) {
  const trend = trendOf(data);
  const more = trend.left > 0 ? ` The table shows ${trend.left} more.` : "";
  if (trend.lines.length === 0)
    return <p className="text-sm text-muted-foreground">{`No milestone has a date in this period.${more}`}</p>;
  const words = new Map(
    data.moves.rows.map((m) => [`${m.milestone_id}:${m.on}`, `${m.title} ${m.text}, ${m.span}. ${m.detail}`]),
  );
  return (
    <div data-trend>
      <p className="mb-2 text-xs text-muted-foreground">The planned date</p>
      <div className="grid grid-cols-[4.5rem_minmax(0,1fr)_0.75rem_9rem]">
        <div aria-hidden className="relative h-72 text-xs text-muted-foreground tabular-nums">
          {trend.months.map((m) => (
            <span key={m.key} className="absolute left-0 -translate-y-1/2 whitespace-nowrap" style={{ top: `${m.y}%` }}>
              {m.label}
            </span>
          ))}
        </div>
        <div aria-hidden className="relative h-72 border-b border-border">
          {trend.months.map((m) => (
            <span key={m.key} className="absolute inset-x-0 h-px bg-border/60" style={{ top: `${m.y}%` }} />
          ))}
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" className="absolute inset-0 size-full overflow-visible">
            {/* The quiet lines go first, so a date that moved stays on top. */}
            {[...trend.lines].reverse().map((l) => (
              <path
                key={l.id}
                d={l.path}
                className={tone(l.row)}
                fill="none"
                stroke="currentColor"
                strokeWidth={2}
                strokeLinejoin="round"
                vectorEffect="non-scaling-stroke"
                data-line
              />
            ))}
          </svg>
          {trend.lines.flatMap((l) =>
            l.marks.map((m) => (
              <span
                key={`${l.id}:${m.on}`}
                className={`absolute flex size-6 -translate-x-1/2 -translate-y-1/2 items-center justify-center hover:z-10 ${tone(l.row)}`}
                style={{ left: `${m.x}%`, top: `${m.y}%` }}
                title={words.get(`${l.id}:${m.on}`) ?? l.row.title}
                data-move
              >
                <span className="size-2 rounded-full bg-current ring-2 ring-card" />
              </span>
            )),
          )}
        </div>
        <svg aria-hidden viewBox="0 0 10 100" preserveAspectRatio="none" className="h-72 w-full">
          {trend.lines.map((l) => (
            <path
              key={l.id}
              d={`M0 ${l.end}L10 ${l.name}`}
              className={tone(l.row)}
              fill="none"
              stroke="currentColor"
              strokeWidth={1}
              vectorEffect="non-scaling-stroke"
            />
          ))}
        </svg>
        <ul className="relative h-72 text-xs">
          {trend.lines.map((l) => (
            <li
              key={l.id}
              className={`absolute inset-x-0 left-1 flex -translate-y-1/2 items-baseline gap-1.5 ${l.row.moved ? "text-foreground" : "text-muted-foreground"}`}
              style={{ top: `${l.name}%` }}
            >
              <MilestoneName head={l.row} onOpen={onOpen} className="font-medium" />
              <span className="shrink-0 whitespace-nowrap tabular-nums">{l.row.due_words}</span>
              <span className="sr-only">{l.row.change}</span>
            </li>
          ))}
        </ul>
        <div aria-hidden className="col-start-2 flex justify-between pt-1 text-xs text-muted-foreground tabular-nums">
          {trendDays(data.from_on ?? "", data.to_on ?? "").map((day) => (
            <span key={day}>{shortDate(day)}</span>
          ))}
        </div>
      </div>
      <p className="mt-2 text-xs text-muted-foreground">
        A line that steps up is a date that moved later. A gray line is a date that did not move.
        {more}
      </p>
    </div>
  );
}

/** The same dates for a narrow pane: one lane for each milestone. */
function Lanes({ data, onOpen }: { data: DateMovesReport; onOpen: (id: string) => void }) {
  const axis = planAxis(data.milestones, data.today ?? "");
  const moved = data.milestones.some((m) => m.first_on);
  return (
    <>
      <div className="border-b border-border" aria-hidden>
        <PlanAxisHead axis={axis} column="" />
      </div>
      <ul>
        {data.milestones.map((row) => (
          <li key={row.id} className="border-b border-border py-2">
            <div className="flex items-start gap-2">
              <MilestoneName
                head={row}
                onOpen={onOpen}
                className="block min-w-0 text-sm font-medium break-words text-foreground"
              />
              <MilestoneStateChip state={row.state} />
            </div>
            <p className="mt-0.5 text-xs text-muted-foreground">{row.change}</p>
            <Lane row={row} axis={axis} was="Before" />
          </li>
        ))}
      </ul>
      {moved ? (
        <p className="mt-2 text-xs text-muted-foreground">A dashed mark is the date before it moved.</p>
      ) : null}
    </>
  );
}

export function DateMovesPanel({ data }: { data: DateMovesReport }) {
  const table = usePanelTable();
  const onOpen = useOpen();
  return (
    <div className="@container space-y-6 pb-2">
      <div>
        <p className="text-xl leading-snug font-semibold text-balance break-words text-foreground">
          {data.answer}
        </p>
        {data.summary ? (
          <p className="mt-1 text-sm break-words text-muted-foreground">{data.summary}</p>
        ) : null}
      </div>
      <Part title={DATE_MOVES_PARTS.each} hint={data.period} aside={data.milestones.length > 0 ? table.button : null}>
        {data.milestones.length > 0 ? (
          <>
            <div className="hidden @lg:block">
              <Trend data={data} onOpen={onOpen} />
            </div>
            <div className="@lg:hidden">
              <Lanes data={data} onOpen={onOpen} />
            </div>
          </>
        ) : null}
        <Lines lines={data.lines} />
        {table.region}
      </Part>
      {data.moves.rows.length > 0 ? (
        <Part title={DATE_MOVES_PARTS.moves} hint="The newest first">
          <ul className="border-t border-border">
            {data.moves.rows.map((m) => (
              <li
                key={`${m.milestone_id}:${m.on}`}
                className="flex items-center gap-3 border-b border-border py-2"
              >
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium break-words text-foreground">
                    <MilestoneName head={{ id: m.milestone_id, title: m.title }} onOpen={onOpen} /> {m.text}
                  </p>
                  <p className="text-xs break-words text-muted-foreground">
                    {m.detail}
                    {m.around ? `. ${m.around}` : ""}
                  </p>
                </div>
                <span className="max-w-[45%] shrink-0 text-right text-xs text-foreground tabular-nums">
                  {m.span}
                </span>
              </li>
            ))}
          </ul>
          <Lines lines={data.moves.lines} />
        </Part>
      ) : null}
    </div>
  );
}
