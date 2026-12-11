import { Badge } from "@cc/ui/blocks";

import type { LeaveRow, PersonRow } from "./data";
import { dayText, isActive, isWorkingDay, kindOf, rangeText, statusOf, type Clash } from "./leave";

/**
 * The fill of a leave by its status, in the hues of the badges: approved is the success hue, and a request that
 * waits is the warning hue, dashed. The kind is in the words of the bar and the detail. A custom screen has no
 * category hue (the frame maps each `--cat-*` slot to the muted ink), so a fill by kind would draw one grey.
 */
export const FILL = {
  approved: "bg-success/70",
  waiting: "border border-dashed border-warning bg-warning/20",
  /** A waiting bar over several days: one dashed outline round the whole bar, not one round each day. */
  waitingMiddle: "border-y border-dashed border-warning bg-warning/20",
} as const;

const fillOf = (status: string) => (status === "approved" ? FILL.approved : FILL.waiting);

/**
 * The classes of an element, each one a plain text. Studio finds the classes of a screen in its quoted texts, and a
 * class inside the `${...}` of a template text is not found, so it gets no CSS. Join plain texts instead.
 */
const join = (...parts: (string | false | null | undefined)[]) => parts.filter(Boolean).join(" ");

const WEEKDAY = ["S", "M", "T", "W", "T", "F", "S"];
const WEEKDAY_NAME = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

interface RosterProps {
  days: string[];
  people: PersonRow[];
  leaves: LeaveRow[];
  clashes: Clash[];
  today: string;
  onOpen: (leave: LeaveRow) => void;
}

/**
 * The month as a roster: one row for each person, one column for each day. A leave is a bar over its days: green
 * when approved, amber and dashed while it waits. A weekend column is shaded. A day with a clash has a mark in its header, and
 * the bars of the people who clash on it get a ring.
 */
export function Roster({ days, people, leaves, clashes, today, onOpen }: RosterProps) {
  const clashDays = new Map<string, Set<string>>();
  for (const c of clashes) for (const p of c.people) clashDays.set(c.day, (clashDays.get(c.day) ?? new Set()).add(p));
  const shown = leaves.filter(isActive);
  const columns = { gridTemplateColumns: `minmax(9rem, 12rem) repeat(${days.length}, minmax(1.75rem, 1fr))` };

  return (
    <div className="overflow-x-auto rounded-xl border border-border bg-card">
      <div role="grid" aria-label="Who is away, by day" aria-rowcount={people.length + 1} className="min-w-[56rem]">
        <div role="row" className="grid border-b border-border" style={columns}>
          <div role="columnheader" className="sticky left-0 z-10 bg-card px-3 py-2 text-xs font-medium text-muted-foreground">Person</div>
          {days.map((day) => {
            const weekend = !isWorkingDay(day);
            const clash = clashDays.has(day);
            const d = Number(day.slice(8));
            const wd = new Date(`${day}T00:00:00Z`).getUTCDay();
            return (
              <div key={day} role="columnheader" aria-label={`${WEEKDAY_NAME[wd]} ${dayText(day)}${clash ? ", a clash" : ""}`}
                className={join("flex flex-col items-center gap-0.5 py-1.5 text-[10px] text-muted-foreground", weekend && "bg-muted/60", clash && "bg-destructive/10")}>
                <span aria-hidden>{WEEKDAY[wd]}</span>
                <span aria-hidden className={join("flex h-5 w-5 items-center justify-center rounded-full text-[11px] tabular-nums", day === today ? "bg-foreground font-semibold text-background" : "text-foreground")}>{d}</span>
                <span aria-hidden className={join("h-1 w-1 rounded-full", clash ? "bg-destructive" : "bg-transparent")} />
              </div>
            );
          })}
        </div>
        {people.map((person) => (
          <div key={person.id} role="row" className="grid border-b border-border last:border-b-0" style={columns}>
            <div role="rowheader" className="sticky left-0 z-10 flex min-w-0 flex-col justify-center bg-card px-3 py-2">
              <span className="truncate text-sm text-foreground">{person.name}</span>
              {person.team ? <span className="truncate text-[11px] text-muted-foreground">{person.team}</span> : null}
            </div>
            {days.map((day) => {
              const leave = shown.find((l) => l.person === person.id && day >= l.startsOn && day <= l.endsOn);
              const weekend = !isWorkingDay(day);
              const cell = join("relative h-10", weekend && "bg-muted/60");
              if (!leave) return <div key={day} role="gridcell" className={cell} />;
              const first = day === leave.startsOn || day === days[0];
              const last = day === leave.endsOn || day === days[days.length - 1];
              const fill = leave.status === "approved"
                ? FILL.approved
                : join(FILL.waitingMiddle, first && "border-l", last && "border-r");
              const ring = clashDays.get(day)?.has(person.id) ? "ring-2 ring-inset ring-destructive" : "";
              const bar = join("absolute inset-y-2", first ? "left-1 rounded-l-md" : "left-0", last ? "right-1 rounded-r-md" : "right-0", fill, ring);
              const label = `${person.name}, ${kindOf(leave.kind).label}, ${rangeText(leave.startsOn, leave.endsOn)}, ${statusOf(leave.status).label}`;
              return (
                <div key={day} role="gridcell" className={cell}>
                  {first ? (
                    <button type="button" aria-label={label} title={label} onClick={() => onOpen(leave)}
                      className={join(bar, "cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring")} />
                  ) : (
                    <span aria-hidden className={bar} onClick={() => onOpen(leave)} />
                  )}
                </div>
              );
            })}
          </div>
        ))}
      </div>
    </div>
  );
}

/** What each fill and mark means. */
export function Legend() {
  return (
    <ul className="flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-muted-foreground" aria-label="Key">
      <li className="flex items-center gap-1.5">
        <span aria-hidden className={join("h-3 w-5 rounded-sm", FILL.approved)} />
        Approved
      </li>
      <li className="flex items-center gap-1.5">
        <span aria-hidden className={join("h-3 w-5 rounded-sm", FILL.waiting)} />
        Waiting for a decision
      </li>
      <li className="flex items-center gap-1.5">
        <span aria-hidden className="h-3 w-5 rounded-sm ring-2 ring-inset ring-destructive" />
        Clash in a team
      </li>
      <li className="flex items-center gap-1.5">
        <span aria-hidden className="h-3 w-5 rounded-sm bg-muted" />
        Weekend
      </li>
    </ul>
  );
}

/**
 * The month as a list, for a narrow screen: each leave that keeps a person away, in date order. With `all`, each
 * leave of `leaves`, the decided ones too, newest first.
 */
export function Agenda({ people, leaves, clashes, onOpen, all }: {
  people: PersonRow[]; leaves: LeaveRow[]; clashes: Clash[]; onOpen: (l: LeaveRow) => void; all?: boolean;
}) {
  const name = (id: string) => people.find((p) => p.id === id)?.name ?? "Someone";
  const clashing = (l: LeaveRow) => clashes.some((c) => c.day >= l.startsOn && c.day <= l.endsOn && c.people.includes(l.person));
  const list = all
    ? [...leaves].sort((a, b) => b.startsOn.localeCompare(a.startsOn))
    : leaves.filter(isActive).sort((a, b) => a.startsOn.localeCompare(b.startsOn));
  return (
    <ul className="flex flex-col divide-y divide-border rounded-xl border border-border bg-card">
      {list.map((l) => (
        <li key={l.id}>
          <button type="button" onClick={() => onOpen(l)}
            className="flex w-full items-center gap-3 px-3 py-2.5 text-left hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring">
            <span aria-hidden className={join("h-8 w-1.5 shrink-0 rounded-full", isActive(l) ? fillOf(l.status) : "bg-muted")} />
            <span className="flex min-w-0 flex-1 flex-col">
              <span className="truncate text-sm text-foreground">{name(l.person)}</span>
              <span className="truncate text-xs text-muted-foreground">{rangeText(l.startsOn, l.endsOn)} · {kindOf(l.kind).label}</span>
            </span>
            <span className="flex shrink-0 flex-col items-end gap-1">
              <Badge variant={statusOf(l.status).badge}>{l.status === "requested" ? "Waiting" : statusOf(l.status).label}</Badge>
              {clashing(l) ? <span className="text-[11px] text-destructive">Clash</span> : null}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}
