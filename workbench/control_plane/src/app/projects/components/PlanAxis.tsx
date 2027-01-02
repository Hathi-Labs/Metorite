/**
 * The date axis of a plan picture (WS-39 EM-13a, EM-13b): the names of the
 * months with "Today", and the lines behind each lane. The plan of one project
 * and the picture of all projects draw one axis. `milestoneLanes.ts` places it.
 */
import { monthBoxes, type PlanAxis } from "../lib/milestoneLanes";

/** The names of the months. `column` puts them over the lanes. */
export function PlanAxisHead({ axis, column }: { axis: PlanAxis; column: string }) {
  return (
    <div className={`relative h-9 text-xs text-muted-foreground ${column}`}>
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
  );
}

/** The line of each month and of today, behind one lane. */
export function PlanAxisLines({ axis }: { axis: PlanAxis }) {
  return (
    <>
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
    </>
  );
}
