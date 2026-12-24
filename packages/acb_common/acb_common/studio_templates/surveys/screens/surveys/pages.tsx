import type { ReactNode } from "react";

import { Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, EmptyState, Icon, Progress } from "@cc/ui/blocks";

import { NO_VIEWER, type Check, type SurveyRow } from "./data";
import { isLate, lateText, mySurveys, nearDay, needsAction, nextStep } from "./surveying";
import { badgesOf } from "./view";

/** What each page of the app needs. */
export interface PageProps {
  rows: readonly SurveyRow[];
  today: string;
  busy: boolean;
  onOpen: (row: SurveyRow) => void;
}

const FOCUS = "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring disabled:opacity-60";
const listClass = "flex flex-col divide-y divide-border rounded-xl border border-border bg-card";

export const oneLine = (text: string): string => text.trim().replace(/\s*\n\s*/g, ", ");
/** How far the checklist is: "8 of 12 answered". */
export const progressText = (r: SurveyRow): string => (r.items ? `${r.items - r.openItems} of ${r.items} answered` : "");

export function RowBadges({ row, today }: { row: SurveyRow; today: string }) {
  return (
    <span className="flex flex-wrap items-center gap-1">
      {row.sample ? <Badge variant="outline">Sample</Badge> : null}
      {badgesOf(row, today).map((b) => <Badge key={b.label} variant={b.tone}>{b.label}</Badge>)}
    </span>
  );
}

/** One survey as a row that a thumb opens. `second` is the line under the site. */
export function SurveyButton(props: Omit<PageProps, "rows"> & { row: SurveyRow; second: string; third?: ReactNode }) {
  const { row, today } = props;
  return (
    <button type="button" disabled={props.busy} onClick={() => props.onOpen(row)} className={`flex w-full flex-col gap-1.5 px-3 py-3 text-left hover:bg-muted/50 ${FOCUS}`}>
      <span className="flex w-full flex-wrap items-start justify-between gap-x-3 gap-y-1">
        <span className="min-w-0 break-words text-sm font-medium text-foreground">{row.site || "No site yet"}</span>
        <RowBadges row={row} today={today} />
      </span>
      <span className="break-words text-xs text-muted-foreground">
        {props.second}
        {isLate(row, today) ? <span className="font-medium text-destructive">{` · ${lateText(row, today)}`}</span> : null}
      </span>
      {props.third}
    </button>
  );
}

/** The surveys of one member: the next one large, with its one step, then the rest. A press of the step starts the survey at once. */
export function MySurveysPage(props: PageProps & { email: string; canWrite: boolean; onStart: (row: SurveyRow) => void }) {
  const { rows, today, busy, email } = props;
  if (!email) return <EmptyState icon="Lock" title="Your surveys do not show" description={NO_VIEWER} />;
  const { todo, coming, waiting } = mySurveys(rows, email, today);
  const [first, ...rest] = todo;
  if (!first && !coming.length && !waiting.length) return <EmptyState icon="ClipboardCheck" title="No survey for you" description="A survey shows here when a member plans it for you." />;
  const section = (title: string, list: SurveyRow[]) => (list.length ? (
    <section className="flex flex-col gap-2">
      <h2 className="text-sm font-medium text-foreground">{title}</h2>
      <ul className={listClass} aria-label={title}>{list.map((r) => <li key={r.id}><SurveyButton {...props} row={r} second={[nearDay(r.day, today), oneLine(r.address)].filter(Boolean).join(" · ")} /></li>)}</ul>
    </section>
  ) : null);
  return (
    <>
      {first ? (
        <Card role="region" aria-label="Your next survey">
          <CardHeader>
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0"><CardDescription>{first.status === "sent back" ? "Sent back to you" : first.status === "in progress" ? "Go on with it" : "Next"}</CardDescription><CardTitle className="break-words text-xl">{first.site}</CardTitle></div>
              <RowBadges row={first} today={today} />
            </div>
          </CardHeader>
          <CardContent className="flex flex-col gap-3 text-sm">
            {first.status === "sent back" && first.reason ? <p className="whitespace-pre-line break-words font-medium text-warning">{first.reason}</p> : null}
            <p className={isLate(first, today) ? "font-medium text-destructive" : "font-medium text-foreground"}>{[nearDay(first.day, today), lateText(first, today)].filter(Boolean).join(", ")}</p>
            {first.address ? <p className="flex min-w-0 items-start gap-2 text-foreground"><Icon name="MapPin" size={16} className="mt-0.5 shrink-0 text-muted-foreground" /><span className="min-w-0 select-text whitespace-pre-line break-words">{first.address}</span></p> : null}
            {first.contact || first.phone ? <p className="flex min-w-0 items-start gap-2 text-foreground"><Icon name="Phone" size={16} className="mt-0.5 shrink-0 text-muted-foreground" /><span className="min-w-0 select-text break-words">{[first.contact, first.phone].filter(Boolean).join(", ")}</span></p> : null}
            {first.items ? <div className="flex flex-col gap-1.5"><Progress aria-label="Items answered" value={Math.round(((first.items - first.openItems) / first.items) * 100)} /><p className="text-xs text-muted-foreground">{progressText(first)}</p></div> : null}
            {first.status === "planned" ? (
              <>
                <Button variant="primary" icon="MapPin" className="h-12 w-full text-base" loading={busy} disabled={busy || !(props.canWrite || first.sample)} onClick={() => props.onStart(first)}>Start the survey</Button>
                <Button variant="ghost" size="sm" disabled={busy} onClick={() => props.onOpen(first)}>Open it first</Button>
              </>
            ) : <Button variant="primary" icon="ClipboardCheck" className="h-12 w-full text-base" disabled={busy} onClick={() => props.onOpen(first)}>Go on with the survey</Button>}
          </CardContent>
        </Card>
      ) : <p className="flex items-center gap-2 text-sm text-foreground"><Icon name="CircleCheck" size={16} className="shrink-0 text-success" />Nothing is left for you today.</p>}
      {section("After that", rest)}
      {section("Coming", coming)}
      {section("Waits for a review", waiting)}
    </>
  );
}

/** One problem that nobody solved, with the survey that holds it. */
export interface OpenProblem {
  survey: SurveyRow;
  checks: readonly Check[];
}

/** What waits for the lead. Each survey stands once in the four lists of surveys, and each open problem stands once under its survey. */
export function NeedsActionPage(props: PageProps & { problems: readonly OpenProblem[] }) {
  const { rows, today, problems } = props;
  const { review, late, free, back } = needsAction(rows, today);
  const count = problems.reduce((n, p) => n + p.checks.length, 0);
  // Each icon stays in an `icon:` pair. The frame loads only the icons that it finds in the text of the files.
  const card = ({ title, icon }: { title: string; icon: string }, n: number, text: string, list: ReactNode) => (n ? (
    <Card key={title} role="region" aria-label={title}>
      <CardHeader><CardTitle className="flex items-center gap-2"><Icon name={icon} size={16} className="shrink-0" />{`${title} ${`(${n})`}`}</CardTitle><CardDescription>{text}</CardDescription></CardHeader>
      <CardContent className="px-1"><ul className="flex flex-col divide-y divide-border" aria-label={title}>{list}</ul></CardContent>
    </Card>
  ) : null);
  const step = (text: string) => <span className="flex min-w-0 items-start gap-1.5 text-sm text-foreground"><Icon name="ArrowRight" size={14} className="mt-0.5 shrink-0 text-muted-foreground" /><span className="min-w-0 break-words">{text}</span></span>;
  const line = (r: SurveyRow, text: string) => <li key={r.id}><SurveyButton {...props} row={r} second={[nearDay(r.day, today), r.surveyorName || r.surveyor, progressText(r)].filter(Boolean).join(" · ")} third={step(text)} /></li>;
  if (!review.length && !late.length && !free.length && !back.length && !count) {
    return <EmptyState icon="CircleCheck" title="Nothing needs action" description="A survey shows here when it waits for a review, is late, has no surveyor or was sent back. An open problem shows here too." />;
  }
  return (
    <>
      {card({ title: "Waits for a review", icon: "ClipboardCheck" }, review.length, "Finished at the site. Check each one, then accept it or send it back.", review.map((r) => line(r, nextStep(r))))}
      {card({ title: "Late", icon: "CalendarClock" }, late.length, "The day is over, and the survey is not finished.", late.map((r) => line(r, r.surveyor ? `Ask ${r.surveyorName || r.surveyor}, or give it a new day.` : "Choose a surveyor and a new day.")))}
      {card({ title: "No surveyor", icon: "User" }, free.length, "Nobody goes there yet.", free.map((r) => line(r, "Choose the surveyor who goes there.")))}
      {card({ title: "Sent back", icon: "RotateCcw" }, back.length, "The surveyor works on it again.", back.map((r) => line(r, oneLine(r.reason))))}
      {card({ title: "Open problems", icon: "TriangleAlert" }, count, "Found at a site, and not solved yet. Open the survey to mark one as solved.", problems.map(({ survey, checks }) => (
        <li key={survey.id}><SurveyButton {...props} row={survey} second={[survey.code, survey.customer].filter(Boolean).join(" · ")}
          third={<span className="flex min-w-0 flex-col gap-1">{checks.map((c) => <span key={c.id} className="break-words text-sm text-foreground"><span className="font-medium">{c.label}</span>{`: ${c.note || "no note yet"}`}</span>)}</span>} /></li>
      )))}
    </>
  );
}

/** The number of surveys and of problems that wait on each page, for the rail. */
export function waitingOn(rows: readonly SurveyRow[], email: string, today: string, problems: readonly OpenProblem[]): { mine: number; lead: number } {
  const n = needsAction(rows, today);
  return { mine: mySurveys(rows, email, today).todo.length, lead: n.review.length + n.late.length + n.free.length + n.back.length + problems.reduce((sum, p) => sum + p.checks.length, 0) };
}

