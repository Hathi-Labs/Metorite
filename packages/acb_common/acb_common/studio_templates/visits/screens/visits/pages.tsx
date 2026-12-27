import type { ReactNode } from "react";

import { Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, EmptyState, Icon } from "@cc/ui/blocks";

import { NO_VIEWER, type VisitRow } from "./data";
import { hoursLine } from "./editor";
import { badgesOf } from "./view";
import {
  addDays, clockText, dayOf, hoursText, isLate, lateText, mondayOf, myDay, nearDay, nextStep, plural, shortDay, slotText, statusOf, timeOf, toPlan, weekOf,
} from "./visiting";

/** What each page of the app needs. */
export interface PageProps {
  rows: readonly VisitRow[];
  today: string;
  now: number;
  busy: boolean;
  /** True for a report whose follow-up has no visit. */
  waits: (row: VisitRow) => boolean;
  onOpen: (row: VisitRow) => void;
}

const FOCUS = "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring disabled:opacity-60";

export const oneLine = (text: string): string => text.trim().replace(/\s*\n\s*/g, ", ");

export function RowBadges({ row, now, waits }: { row: VisitRow; now: number; waits: boolean }) {
  return (
    <span className="flex flex-wrap items-center gap-1">
      {row.sample ? <Badge variant="outline">Sample</Badge> : null}
      {badgesOf(row, now, waits).map((b) => <Badge key={b.label} variant={b.tone}>{b.label}</Badge>)}
    </span>
  );
}

/** One visit as a row that a thumb opens. `second` is the line under the customer. */
export function VisitButton(props: PageProps & { row: VisitRow; second: string; third?: ReactNode }) {
  const { row, now, busy } = props;
  return (
    <button type="button" disabled={busy} onClick={() => props.onOpen(row)} className={["flex w-full flex-col gap-1.5 px-3 py-3 text-left hover:bg-muted/50", FOCUS].join(" ")}>
      <span className="flex w-full flex-wrap items-start justify-between gap-x-3 gap-y-1">
        <span className="min-w-0 break-words text-sm font-medium text-foreground">{row.customer || "No customer yet"}</span>
        <RowBadges row={row} now={now} waits={props.waits(row)} />
      </span>
      <span className="break-words text-xs text-muted-foreground">
        {props.second}
        {isLate(row, now) ? <span className="font-medium text-destructive">{[" · ", lateText(row, now)].join("")}</span> : null}
      </span>
      {props.third}
    </button>
  );
}

const listClass = "flex flex-col divide-y divide-border rounded-xl border border-border bg-card";

/**
 * The day of one engineer: the next visit large, with its one step, then the rest of today in order. A press of the step
 * on this page takes it at once, so the engineer at the door needs one tap.
 */
export function MyDayPage(props: PageProps & { email: string; canWrite: boolean; onStep: (row: VisitRow) => void }) {
  const { rows, today, now, busy, email } = props;
  const { todo, over, tomorrow } = myDay(rows, email, today);
  const [first, ...rest] = todo;
  const later = tomorrow.length ? [plural(tomorrow.length, "visit", "visits"), "tomorrow. The first one is at", [clockText(timeOf(tomorrow[0].startsAt) ?? 0), ","].join(""), tomorrow[0].customer].join(" ") : "";
  if (!email) return <EmptyState icon="Lock" title="Your day does not show" description={NO_VIEWER} />;
  if (!first && !over.length) {
    return <EmptyState icon="CalendarCheck" title="No visit for you today" description={later ? [later, "."].join("") : "A visit shows here when a coordinator plans it for you."} />;
  }
  const line = (r: VisitRow) => [dayOf(r) === today ? hoursText(r) : slotText(r, today), oneLine(r.address)].filter(Boolean).join(" · ");
  return (
    <>
      {first ? (
        <Card role="region" aria-label="Your next visit">
          <CardHeader>
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0">
                <CardDescription>{first.status === "planned" ? "Next" : statusOf(first.status).label}</CardDescription>
                <CardTitle className="break-words text-xl">{first.customer}</CardTitle>
              </div>
              <RowBadges row={first} now={now} waits={false} />
            </div>
          </CardHeader>
          <CardContent className="flex flex-col gap-3 text-sm">
            <p className={isLate(first, now) ? "font-medium text-destructive" : "font-medium text-foreground"}>{[nearDay(dayOf(first), today), hoursLine(first), lateText(first, now)].filter(Boolean).join(", ")}</p>
            <p className="flex min-w-0 items-start gap-2 text-foreground"><Icon name="MapPin" size={16} className="mt-0.5 shrink-0 text-muted-foreground" /><span className="min-w-0 select-text whitespace-pre-line break-words">{first.address || "No address yet"}</span></p>
            {first.contact || first.phone ? <p className="flex min-w-0 items-start gap-2 text-foreground"><Icon name="Phone" size={16} className="mt-0.5 shrink-0 text-muted-foreground" /><span className="min-w-0 select-text break-words">{[first.contact, first.phone].filter(Boolean).join(", ")}</span></p> : null}
            <p className="flex min-w-0 items-start gap-2 text-foreground"><Icon name="ClipboardList" size={16} className="mt-0.5 shrink-0 text-muted-foreground" /><span className="min-w-0 whitespace-pre-line break-words">{first.job}</span></p>
            {first.status === "on site" ? (
              <Button variant="primary" icon="FileText" className="h-12 w-full text-base" disabled={busy} onClick={() => props.onOpen(first)}>Write the report</Button>
            ) : (
              <Button variant="primary" icon={first.status === "planned" ? "Truck" : "MapPin"} className="h-12 w-full text-base" loading={busy} disabled={busy || !(props.canWrite || first.sample)} onClick={() => props.onStep(first)}>
                {first.status === "planned" ? "I am on my way" : "I am on site"}
              </Button>
            )}
            {first.status === "on site" ? null : <Button variant="ghost" size="sm" disabled={busy} onClick={() => props.onOpen(first)}>Open the visit</Button>}
          </CardContent>
        </Card>
      ) : <p className="flex items-center gap-2 text-sm text-foreground"><Icon name="CircleCheck" size={16} className="shrink-0 text-success" />Each visit of today is over.</p>}
      {rest.length ? (
        <section className="flex flex-col gap-2">
          <h2 className="text-sm font-medium text-foreground">After that</h2>
          <ul className={listClass} aria-label="After that">{rest.map((r) => <li key={r.id}><VisitButton {...props} row={r} second={line(r)} /></li>)}</ul>
        </section>
      ) : null}
      {over.length ? (
        <section className="flex flex-col gap-2">
          <h2 className="text-sm font-medium text-foreground">Over today</h2>
          <ul className={listClass} aria-label="Over today">{over.map((r) => <li key={r.id}><VisitButton {...props} row={r} second={line(r)} /></li>)}</ul>
        </section>
      ) : null}
      {later ? <p className="text-xs text-muted-foreground">{[later, "."].join("")}</p> : null}
    </>
  );
}

/** The week of each engineer: a grid on a wide page, and the days of each engineer on a phone. */
export function WeekPage(props: PageProps & { monday: string; loading: boolean; onWeek: (monday: string) => void; onNew: (day: string) => void; canNew: boolean }) {
  const { rows, today, now, busy, monday, onWeek } = props;
  const week = weekOf(rows, monday);
  const days = Array.from({ length: 7 }, (_, i) => addDays(monday, i));
  const here = monday === mondayOf(today);
  const chip = (r: VisitRow) => (
    <button key={r.id} type="button" disabled={busy} onClick={() => props.onOpen(r)}
      className={["flex w-full min-w-0 flex-col gap-0.5 rounded-md border px-2 py-1.5 text-left text-xs hover:bg-muted/50", FOCUS, isLate(r, now) ? "border-destructive" : r.status === "missed" || !r.engineer ? "border-warning" : "border-border"].join(" ")}>
      <span className={isLate(r, now) ? "font-medium text-destructive" : "font-medium text-foreground"}>{clockText(timeOf(r.startsAt) ?? 0)}</span>
      <span className="break-words text-foreground">{r.customer}</span>
      {r.status !== "planned" ? <span className="text-muted-foreground">{statusOf(r.status).label}</span> : null}
    </button>
  );
  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="secondary" size="icon-sm" icon="ChevronLeft" aria-label="The week before" onClick={() => onWeek(addDays(monday, -7))} />
        <Button variant="secondary" size="icon-sm" icon="ChevronRight" aria-label="The week after" onClick={() => onWeek(addDays(monday, 7))} />
        <h2 className="text-sm font-medium text-foreground">{[shortDay(monday), "to", shortDay(days[6]), days[6].slice(0, 4)].join(" ")}</h2>
        {here ? null : <Button variant="ghost" size="sm" onClick={() => onWeek(mondayOf(today))}>This week</Button>}
        {props.loading ? <span role="status" className="text-xs text-muted-foreground">Reading this week</span> : null}
      </div>
      {week.length ? (
        <>
          <div className="hidden overflow-x-auto rounded-xl border border-border bg-card @[64rem]:block">
            <table className="w-full table-fixed border-collapse text-sm">
              <thead>
                <tr className="border-b border-border">
                  <th scope="col" className="w-36 px-3 py-2 text-left text-xs font-medium text-muted-foreground">Engineer</th>
                  {days.map((d) => <th key={d} scope="col" className={["px-2 py-2 text-left text-xs font-medium", d === today ? "text-foreground" : "text-muted-foreground"].join(" ")}>{d === today ? [shortDay(d), "(today)"].join(" ") : shortDay(d)}</th>)}
                </tr>
              </thead>
              <tbody>
                {week.map((w) => (
                  <tr key={w.engineer || "nobody"} className="border-b border-border align-top last:border-b-0">
                    <th scope="row" className="break-words px-3 py-2 text-left text-sm font-medium text-foreground">{w.name}</th>
                    {w.days.map((list, i) => <td key={days[i]} className={["px-1.5 py-2", days[i] === today ? "bg-muted/40" : ""].join(" ")}><div className="flex flex-col gap-1.5">{list.map(chip)}</div></td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex flex-col gap-4 @[64rem]:hidden">
            {week.map((w) => (
              <section key={w.engineer || "nobody"} className="flex flex-col gap-2">
                <h3 className="text-sm font-medium text-foreground">{w.name}</h3>
                <ul className={listClass} aria-label={w.name}>
                  {w.days.flatMap((list, i) => list.map((r) => <li key={r.id}><VisitButton {...props} row={r} second={[nearDay(days[i], today), hoursText(r)].join(", ")} /></li>))}
                </ul>
              </section>
            ))}
          </div>
        </>
      ) : props.loading ? null : (
        <EmptyState icon="CalendarDays" title="No visit in this week" description="Plan one, or look at another week."
          action={<Button variant="secondary" size="sm" icon="Plus" disabled={!props.canNew} onClick={() => props.onNew(here ? today : monday)}>Plan a visit</Button>} />
      )}
    </>
  );
}

/** What waits for the coordinator, each visit once: late, missed, no engineer, and the reports with follow-up work. */
export function ToPlanPage(props: PageProps) {
  const { rows, today, now, waits } = props;
  const { late, missed, free, follow } = toPlan(rows, now, waits);
  // Each icon stays in an `icon:` pair. The frame loads only the icons that it finds in the text of the files.
  const section = ({ title, icon }: { title: string; icon: string }, text: string, list: VisitRow[], detail: (r: VisitRow) => string, reason?: (r: VisitRow) => string) => (list.length ? (
    <Card key={title} role="region" aria-label={title}>
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><Icon name={icon} size={16} className="shrink-0" />{[title, ["(", list.length, ")"].join("")].join(" ")}</CardTitle>
        <CardDescription>{text}</CardDescription>
      </CardHeader>
      <CardContent className="px-1">
        <ul className="flex flex-col divide-y divide-border">
          {list.map((r) => (
            <li key={r.id}>
              <VisitButton {...props} row={r} second={[slotText(r, today), r.engineerName || r.engineer].filter(Boolean).join(" · ")}
                third={<>{reason?.(r) ? <span className="break-words text-sm text-foreground">{reason(r)}</span> : null}<span className="flex min-w-0 items-start gap-1.5 text-sm text-foreground"><Icon name="ArrowRight" size={14} className="mt-0.5 shrink-0 text-muted-foreground" /><span className="min-w-0 break-words">{detail(r)}</span></span></>} />
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  ) : null);
  if (!late.length && !missed.length && !free.length && !follow.length) {
    return <EmptyState icon="CircleCheck" title="Nothing waits for a plan" description="A visit shows here when it is late, was missed or has no engineer. A report shows here when its follow-up has no visit." />;
  }
  return (
    <>
      {section({ title: "Late", icon: "CalendarClock" }, "The time is past. Call the engineer, or give the visit a new time.", late, (r) => (r.status === "on site" ? "Ask the engineer for the report." : r.engineer ? ["Call", [r.engineerName || r.engineer, "."].join("")].join(" ") : nextStep(r)))}
      {section({ title: "Missed", icon: "TriangleAlert" }, "Each one needs a new time.", missed, () => "Give it a new time.", (r) => r.why)}
      {section({ title: "No engineer", icon: "User" }, "Nobody goes there yet.", free, (r) => nextStep(r))}
      {section({ title: "Follow-up work", icon: "Wrench" }, "The report asks for more work, and no visit is planned for it.", follow, (r) => oneLine(r.followUp))}
    </>
  );
}

/** The number of visits that wait on each page, for the rail. */
export function waiting(rows: readonly VisitRow[], email: string, today: string, now: number, waits: (row: VisitRow) => boolean): { mine: number; plan: number } {
  const p = toPlan(rows, now, waits);
  return { mine: myDay(rows, email, today).todo.length, plan: p.late.length + p.missed.length + p.free.length + p.follow.length };
}

