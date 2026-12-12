"use client";

/**
 * "Leads by month" and "Which source pays", on the Reports tab under the Funnel
 * (CRX 5d, task 6126). They show only for an org on `CRM_COHORTS_ORGS`
 * (`GET /crm/mode` says `cohorts`).
 *
 * ⚠️ **This file computes nothing.** Each number and each amount comes from
 * `routes/crm/cohorts.py`. `../lib/leadReports.ts` holds the words.
 *
 * Interaction: a member scrolls to "Which source pays" and sees each source with
 * its leads, its deals and the money it won. A press on a number opens the
 * records behind it, under the row.
 *
 * Each card reads only when it comes into view.
 */

import { useEffect, useRef, useState } from "react";

import Icon from "@/components/Icon";
import { ModeSwitch } from "@/components/ModeSwitch";
import Button from "@/components/ui/Button";
import InfoTip from "@/components/ui/InfoTip";
import SelectButton from "@/components/ui/SelectButton";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { useCachedResource } from "@/lib/useCachedResource";
import { getLeadsByMonth, getLeadsByMonthRecords, getSourceRecords, getSources } from "../lib/api";
import { money } from "../lib/format";
import { dateLine, rangeDays, RANGE_OPTIONS, type RangeKey } from "../lib/funnel";
import { pushOnPlainClick } from "../lib/history";
import {
  monthText,
  reportRecordHref,
  undatedLine,
  usualTime,
  wonText,
  type MonthsReport,
  type ReportDates,
  type ReportRecord,
  type ReportRecords,
  type SourcesReport,
  type Touch,
} from "../lib/leadReports";

export default function LeadReports({ reloadToken = 0 }: { reloadToken?: number }) {
  return (
    <>
      <MonthsCard reloadToken={reloadToken} />
      <SourcesCard reloadToken={reloadToken} />
    </>
  );
}

/** True from the moment that the element first comes into view. */
function useSeen() {
  const ref = useRef<HTMLElement>(null);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (seen || !el) return;
    if (typeof IntersectionObserver === "undefined") {
      setSeen(true);
      return;
    }
    const io = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) setSeen(true);
    });
    io.observe(el);
    return () => io.disconnect();
  }, [seen]);
  return { ref, seen };
}

/** Keep the zone of the last answer. The days of a range are days of that zone. */
function useZone(zone: string | undefined, keep: (zone: string) => void) {
  useEffect(() => {
    if (zone) keep(zone);
  }, [zone, keep]);
}

/** One read of a card, only after the card came into view. */
function useReport<T>(name: string, inputs: object, seen: boolean, reloadToken: number, get: () => Promise<T>) {
  const res = useCachedResource<T>(seen ? `crm:lead-report:${name}:${JSON.stringify(inputs)}` : null, get);
  const { refresh } = res;
  // A press of Refresh reads again. The numbers of before stay until then.
  const last = useRef(reloadToken);
  useEffect(() => {
    if (last.current === reloadToken) return;
    last.current = reloadToken;
    if (seen) refresh();
  }, [reloadToken, refresh, seen]);
  return res;
}

export function MonthsCard({ reloadToken }: { reloadToken: number }) {
  const { ref, seen } = useSeen();
  const [range, setRange] = useState<RangeKey>("365");
  const [zone, setZone] = useState<string>();
  const dates = rangeDays(range, new Date(), zone);
  const res = useReport("months", dates, seen, reloadToken, () => getLeadsByMonth(dates));
  useZone(res.data?.zone, setZone);
  return (
    <Card
      cardRef={ref}
      name="months"
      title="Leads by month"
      blurb="The new leads of each month, and what became of them."
      method="Each number is about the leads that came in during that month. A lead of October that was won in December counts in October. Won means that a deal of the lead was won, also when it was opened again later. The usual time shows when at least five leads have a recorded date."
      controls={<DatesPick value={range} onPick={setRange} />}
      res={res}
    >
      {/* A new question or a Refresh closes the list of records: they are of the old one. */}
      {res.data && <MonthsView key={JSON.stringify([dates, reloadToken])} report={res.data} dates={dates} />}
    </Card>
  );
}

export function MonthsView({ report, dates }: { report: MonthsReport; dates: ReportDates }) {
  const [open, setOpen] = useState<string | null>(null);
  const note = undatedLine(report.undated, false);
  return (
    <>
      {report.months.length === 0 ? (
        <Empty>No lead came in during these dates.</Empty>
      ) : (
        <>
          <Head words={["Month", "New leads", "Became deals", "Won", "Usual time"]} />
          <ul className="divide-y divide-border">
            {report.months.map((m) => {
              const id = (what: string) => `${m.month} ${what}`;
              const cell = (what: string, label: string, n: number) => (
                <NumberCell
                  label={label}
                  n={n}
                  of={monthText(m.month)}
                  open={open === id(what)}
                  onPress={() => setOpen(open === id(what) ? null : id(what))}
                />
              );
              const what = open?.startsWith(`${m.month} `) ? open.split(" ")[1] : null;
              return (
                <li key={m.month} className="py-2">
                  <div className={ROW}>
                    <span className="col-span-full min-w-0 text-xs font-medium text-foreground sm:col-span-1">
                      {monthText(m.month)}
                    </span>
                    {cell("entered", "New leads", m.entered)}
                    {cell("deals", "Deals", m.deals)}
                    {cell("won", "Won", m.won)}
                    <span className="col-span-full min-w-0 text-xs text-muted-foreground sm:col-span-1 sm:text-right">
                      {usualTime(m) ?? <span className="hidden sm:inline">—</span>}
                    </span>
                  </div>
                  {what && (
                    <Records
                      key={open}
                      read={(page) => getLeadsByMonthRecords({ ...dates, month: m.month, what, page })}
                    />
                  )}
                </li>
              );
            })}
          </ul>
        </>
      )}
      <Notes lines={[dateLine(report), note]} />
    </>
  );
}

export function SourcesCard({ reloadToken }: { reloadToken: number }) {
  const { ref, seen } = useSeen();
  const [range, setRange] = useState<RangeKey>("365");
  const [touch, setTouch] = useState<Touch>("first");
  const [zone, setZone] = useState<string>();
  const dates = rangeDays(range, new Date(), zone);
  const asked = { ...dates, touch };
  const res = useReport("sources", asked, seen, reloadToken, () => getSources(asked));
  useZone(res.data?.zone, setZone);
  // The switch stays on screen while the other touch loads.
  const [offered, setOffered] = useState(false);
  useEffect(() => {
    if (res.data) setOffered(res.data.touch !== null);
  }, [res.data]);
  return (
    <Card
      cardRef={ref}
      name="sources"
      title="Which source pays"
      blurb="Where your leads come from, and the money that they brought."
      method={`These are the leads that came in during these dates, and what they have won up to now. The money of a deal goes to one source only.${offered ? " Source is the source field of the lead. Last form is the source of the last web form that it sent." : ""}`}
      controls={
        <>
          <DatesPick value={range} onPick={setRange} />
          {offered && (
            <ModeSwitch<Touch>
              modes={[
                { id: "first", icon: "ArrowRight", label: "Source" },
                { id: "latest", icon: "ChevronsRight", label: "Last form" },
              ]}
              mode={touch}
              onPick={setTouch}
              label="Which source counts"
            />
          )}
        </>
      }
      res={res}
    >
      {res.data && <SourcesView key={JSON.stringify([asked, reloadToken])} report={res.data} asked={asked} />}
    </Card>
  );
}

export function SourcesView({ report, asked }: { report: SourcesReport; asked: ReportDates & { touch: Touch } }) {
  const [open, setOpen] = useState<{ key: string; what: string } | null>(null);
  const dated = Boolean(report.date_from || report.date_to);
  return (
    <>
      {report.rows.length === 0 ? (
        <Empty>No lead came in during these dates.</Empty>
      ) : (
        <>
          <Head words={["Source", "New leads", "Deals", "Won", "Won amount"]} />
          <ul className="divide-y divide-border">
            {report.rows.map((row) => {
              const cell = (what: string, label: string, n: number) => {
                const shown = open?.key === row.key && open.what === what;
                return (
                  <NumberCell
                    label={label}
                    n={n}
                    of={row.name}
                    open={shown}
                    onPress={() => setOpen(shown ? null : { key: row.key, what })}
                  />
                );
              };
              return (
                <li key={row.key} className="py-2" data-source-row={row.key}>
                  <div className={ROW}>
                    <span
                      className={`col-span-full min-w-0 break-words text-xs font-medium sm:col-span-1 ${row.key === "none" ? "text-muted-foreground" : "text-foreground"}`}
                    >
                      {row.name}
                    </span>
                    {cell("leads", "New leads", row.leads)}
                    {cell("deals", "Deals", row.deals)}
                    {cell("won", "Won", row.won)}
                    <Amount amounts={row.won_amounts} />
                  </div>
                  {open?.key === row.key && (
                    <Records
                      key={`${row.key} ${open.what}`}
                      read={(page) => getSourceRecords({ ...asked, source: row.key, what: open.what, page })}
                    />
                  )}
                </li>
              );
            })}
            <li className="py-2" data-source-total="">
              <div className={`${ROW} font-semibold`}>
                <span className="col-span-full min-w-0 text-xs text-foreground sm:col-span-1">All sources</span>
                <NumberCell label="New leads" n={report.total.leads} of="All sources" />
                <NumberCell label="Deals" n={report.total.deals} of="All sources" />
                <NumberCell label="Won" n={report.total.won} of="All sources" />
                <Amount amounts={report.total.won_amounts} />
              </div>
            </li>
          </ul>
        </>
      )}
      <Notes lines={[dateLine(report), dated ? undatedLine(report.undated, true) : null]} />
    </>
  );
}

// ── The parts of a card ───────────────────────────────────────────────────

/** A phone shows the name on its own line. A wide page shows one row. */
const ROW =
  "grid grid-cols-3 items-baseline gap-x-3 gap-y-1 sm:grid-cols-[minmax(0,1fr)_4.5rem_5.5rem_4rem_minmax(0,11rem)]";

function Head({ words }: { words: readonly string[] }) {
  return (
    <div aria-hidden className={`${ROW} hidden pb-1 text-xs text-muted-foreground sm:grid`}>
      {words.map((word, i) => (
        <span key={word} className={i === 0 ? "" : "text-right"}>
          {word}
        </span>
      ))}
    </div>
  );
}

/** One number. With `onPress`, it opens its records. */
function NumberCell({
  label,
  n,
  of,
  open = false,
  onPress,
}: {
  label: string;
  n: number;
  /** The row of the number, for a screen reader. */
  of: string;
  open?: boolean;
  onPress?: () => void;
}) {
  return (
    <span className="min-w-0 text-xs tabular-nums sm:text-right">
      {onPress && n > 0 ? (
        <Button
          variant="text"
          size="sm"
          aria-expanded={open}
          aria-label={`${label}, ${of}: ${n}. Open the records`}
          onClick={onPress}
          className="!h-auto !min-h-0 !px-0"
        >
          <span className="text-xs font-medium tabular-nums text-primary">{n}</span>
        </Button>
      ) : (
        <span className={n > 0 ? "text-foreground" : "text-muted-foreground"}>{n}</span>
      )}
      <span className="ml-1 text-muted-foreground sm:sr-only">{label}</span>
    </span>
  );
}

function Amount({ amounts }: { amounts: SourcesReport["total"]["won_amounts"] }) {
  const text = wonText(amounts);
  return (
    <span className="col-span-full min-w-0 break-words text-xs tabular-nums text-foreground sm:col-span-1 sm:text-right">
      {text || <span className="hidden text-muted-foreground sm:inline">—</span>}
      {text && <span className="ml-1 font-normal text-muted-foreground sm:sr-only">won</span>}
    </span>
  );
}

function DatesPick({ value, onPick }: { value: RangeKey; onPick: (next: RangeKey) => void }) {
  return (
    <label className="flex items-center gap-2 text-xs text-muted-foreground">
      Dates
      <SelectButton
        label="Dates"
        value={value}
        options={RANGE_OPTIONS}
        defaultValue="365"
        onChange={(v) => onPick(v as RangeKey)}
        widthClass="w-40"
      />
    </label>
  );
}

function Card({
  cardRef,
  name,
  title,
  blurb,
  method,
  controls,
  res,
  children,
}: {
  cardRef: React.RefObject<HTMLElement | null>;
  name: string;
  title: string;
  blurb: string;
  method: string;
  controls: React.ReactNode;
  res: { data: unknown; error: string | null; refresh: () => void };
  children: React.ReactNode;
}) {
  return (
    <section
      ref={cardRef}
      aria-label={title}
      data-lead-report={name}
      className="rounded-xl border border-border bg-card p-4 sm:p-5"
    >
      <h2 className="text-sm font-semibold text-foreground">{title}</h2>
      <p className="mt-0.5 flex items-center gap-1 text-xs text-muted-foreground">
        {blurb}
        <InfoTip label={`How ${title.toLowerCase()} is worked out`}>{method}</InfoTip>
      </p>
      <div className="mt-4 space-y-4">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">{controls}</div>
        {res.error && (
          <div role="alert" className="flex flex-wrap items-center gap-3 rounded-lg border border-warning/40 bg-warning/10 p-3">
            <Icon name="AlertTriangle" className="h-3.5 w-3.5 text-warning" />
            <p className="min-w-0 flex-1 text-xs text-foreground">
              {res.data ? "The report did not load again. These are the numbers from before." : "The report did not load."}
            </p>
            <Button variant="secondary" size="sm" onClick={res.refresh}>
              Try again
            </Button>
          </div>
        )}
        {res.data ? <div>{children}</div> : !res.error && <SkeletonRows count={4} label={`Reading ${title.toLowerCase()}`} />}
      </div>
    </section>
  );
}

function Notes({ lines }: { lines: readonly (string | null)[] }) {
  return (
    <ul className="mt-3 space-y-1 border-t border-border pt-3 text-xs text-muted-foreground">
      {lines.filter(Boolean).map((line) => (
        <li key={line}>{line}</li>
      ))}
    </ul>
  );
}

function Empty({ children }: { children: React.ReactNode }) {
  return <p className="py-6 text-center text-xs text-muted-foreground">{children}</p>;
}

/** The records behind one number, under its row. */
function Records({ read }: { read: (page: number) => Promise<ReportRecords> }) {
  const [rows, setRows] = useState<ReportRecord[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const asked = useRef("");
  useEffect(() => {
    const key = `${page} ${attempt}`;
    if (asked.current === key) return;
    asked.current = key;
    setState("loading");
    read(page)
      .then((got) => {
        setRows((before) => (page === 1 ? got.rows : [...before, ...got.rows]));
        setTotal(got.total);
        setState("ready");
      })
      .catch(() => setState("error"));
  }, [read, page, attempt]);
  const again = (
    <Button variant="secondary" size="sm" onClick={() => setAttempt((n) => n + 1)}>
      Try again
    </Button>
  );
  return (
    <div className="mt-2 rounded-lg border border-border bg-background p-2" data-lead-report-records="">
      {rows.length === 0 ? (
        state === "error" ? (
          <div role="alert" className="flex flex-wrap items-center gap-3 p-2">
            <p className="min-w-0 flex-1 text-xs text-foreground">The records did not load.</p>
            {again}
          </div>
        ) : state === "loading" ? (
          <SkeletonRows count={3} label="Reading the records" />
        ) : (
          <Empty>No record here now.</Empty>
        )
      ) : (
        <>
          <ul className="divide-y divide-border">
            {rows.map((r) => (
              <li key={r.id} className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 px-2 py-1.5 text-xs">
                <a
                  href={reportRecordHref(r)}
                  onClick={(e) => pushOnPlainClick(e, reportRecordHref(r))}
                  className="min-w-0 break-words font-medium text-primary hover:underline"
                >
                  {r.name || "No name"}
                </a>
                <span className="min-w-0 break-words text-muted-foreground">{r.stage}</span>
                {r.kind === "deal" && (
                  <span className="tabular-nums text-foreground">
                    {r.amount === null ? "No amount" : money(r.amount, r.currency ?? undefined)}
                  </span>
                )}
              </li>
            ))}
          </ul>
          <div className="flex flex-wrap items-center justify-between gap-2 px-2 pt-2 text-xs text-muted-foreground">
            <span>
              {rows.length} of {total}
            </span>
            {state === "error" ? (
              <span role="alert" className="flex items-center gap-2 text-foreground">
                The records did not load. {again}
              </span>
            ) : (
              rows.length < total && (
                <Button variant="secondary" size="sm" loading={state === "loading"} onClick={() => setPage((n) => n + 1)}>
                  Show more
                </Button>
              )
            )}
          </div>
        </>
      )}
    </div>
  );
}
