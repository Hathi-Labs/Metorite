"use client";

/**
 * The Results tab of a saved form (CRM-M10-UX-2, tasks 5012 and 5892).
 *
 * It lists the stored answers of the form, newest first, with "Load more" by the
 * cursor of `GET /crm/forms/{id}/submissions?detail=1`. The counts at the top come
 * from the route and cover the whole form, or the range of dates that the member
 * picked (task 6103), never the page that is loaded. A row
 * opens to show each answer with its question. An answer whose question left the
 * form shows "Removed".
 *
 * Everything a visitor typed (answers, page address) is outside data. It is drawn
 * as plain text. No HTML is made from it, and no address becomes a link.
 */

import { useEffect, useState } from "react";

import { EmptyState } from "@/components/EmptyState";
import { StatusChip } from "@/components/StatusChip";
import Button from "@/components/ui/Button";
import SelectButton from "@/components/ui/SelectButton";
import { Skeleton } from "@/components/ui/Skeleton";
import { getFormsApi } from "../../lib/forms/formsApi";
import { formsErrorMessage } from "../../lib/forms/formsErrors";
import {
  answerRows,
  outcomeAccent,
  outcomeLabel,
  pageText,
  rangeEmpty,
  rangeNote,
  recordLink,
  RESULT_RANGES,
  sinceOf,
  whenText,
  whoOf,
} from "../../lib/forms/resultsModel";
import type { FormRange } from "../../lib/urlState";
import type { Form, FormField, Submission, SubmissionCounts } from "../../lib/forms/types";

export const RESULTS_EMPTY = "No answers yet.";
export const RESULTS_EMPTY_HINT = "Answers show here when a visitor sends the form. Share the form to start.";
export const NO_ANSWERS_LINE = "This answer has no stored text.";

/** "3 deals, 1 won" when the route sent the deal counts (WF-5a), else "". */
function dealsText(deals: number | undefined, won: number | undefined): string {
  if (deals === undefined) return "";
  const fmt = (n: number) => new Intl.NumberFormat("en-US").format(n);
  return `${fmt(deals)} ${deals === 1 ? "deal" : "deals"}, ${fmt(won ?? 0)} won`;
}

function Counts({ counts }: { counts: SubmissionCounts }) {
  const fmt = (n: number) => new Intl.NumberFormat("en-US").format(n);
  const all = dealsText(counts.deals, counts.won);
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm" data-forms-counts="">
      <span className="font-medium text-foreground">
        {fmt(counts.total)} {counts.total === 1 ? "answer" : "answers"}
      </span>
      {all ? (
        <span className="font-medium text-foreground" data-forms-deals="">
          {all}
        </span>
      ) : null}
      {counts.by_tag.length > 1 || counts.by_tag.some((c) => c.tag) ? (
        <ul className="flex w-full min-w-0 flex-col gap-y-1 text-muted-foreground @md:w-auto @md:flex-row @md:flex-wrap @md:gap-x-3" aria-label={all ? "Answers and deals for each source tag" : "Answers for each source tag"}>
          {counts.by_tag.map((c) => {
            const line = dealsText(c.deals, c.won);
            return (
              <li key={c.tag ?? ""} className="min-w-0 break-words">
                {c.tag || "No tag"}: <span className="text-foreground">{fmt(c.count)}</span>{" "}{c.count === 1 ? "answer" : "answers"}
                {line ? <span>{`, ${line}`}</span> : null}
              </li>
            );
          })}
        </ul>
      ) : null}
    </div>
  );
}

/** One row. `defaultOpen` lets a test draw it open, since the server render has no click. */
export function ResultRow({ item, fields, defaultOpen = false }: { item: Submission; fields: readonly FormField[]; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  const link = recordLink(item.record);
  const rows = answerRows(fields, item.answers);
  const page = pageText(item.page_url);
  const panel = `result-${item.id}`;
  return (
    <li className="p-3" data-forms-result={item.id}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <Button
          variant="ghost"
          size="sm"
          icon={open ? "ChevronDown" : "ChevronRight"}
          aria-expanded={open}
          aria-controls={panel}
          aria-label={`${open ? "Hide" : "Show"} the answers of ${whoOf(fields, item.answers)}`}
          onClick={() => setOpen((v) => !v)}
        >
          <span className="font-medium text-foreground">{whoOf(fields, item.answers)}</span>
        </Button>
        <StatusChip accent={outcomeAccent(item.outcome)} label={outcomeLabel(item.outcome)} />
        <span className="text-xs text-muted-foreground">{whenText(item.created_at)}</span>
        {item.tag ? <span className="text-xs text-muted-foreground">Source: {item.tag}</span> : null}
        {page ? <span className="min-w-0 break-all text-xs text-muted-foreground">Page: {page}</span> : null}
        {link ? (
          <a href={link.href} target="_blank" rel="noopener noreferrer" className="text-xs font-medium text-primary hover:underline">
            {link.label}
          </a>
        ) : null}
      </div>
      {open ? (
        <dl id={panel} className="mt-2 space-y-2 border-t border-border pt-2" data-forms-answers="">
          {rows.length === 0 ? <p className="text-xs text-muted-foreground">{NO_ANSWERS_LINE}</p> : null}
          {rows.map((r) => (
            <div key={r.key} className="grid gap-0.5 @md:grid-cols-[minmax(0,12rem)_minmax(0,1fr)] @md:gap-3">
              <dt className={`min-w-0 break-words text-xs ${r.removed ? "italic text-muted-foreground" : "font-medium text-foreground"}`}>{r.label}</dt>
              <dd className="min-w-0 whitespace-pre-wrap break-words text-sm text-foreground">{r.value || "No answer"}</dd>
            </div>
          ))}
        </dl>
      ) : null}
    </li>
  );
}

export type ResultsViewProps = {
  fields: readonly FormField[];
  items: Submission[] | null;
  counts: SubmissionCounts | null;
  error: string | null;
  hasMore: boolean;
  loadingMore: boolean;
  onMore: () => void;
  onRetry: () => void;
  onShare: () => void;
  /** The range of dates on show. */
  range?: FormRange;
  /** Absent: the results of deals are off for the org, so there is no range to pick (`CRM_FORM_RESULTS_ORGS`). */
  onRange?: (range: FormRange) => void;
};

/** The dates of the results: the choice, and what it counts. */
function Range({ range, onRange }: { range: FormRange; onRange: (range: FormRange) => void }) {
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5" data-forms-range="">
      <label className="flex items-center gap-2 text-xs text-muted-foreground">
        Dates
        <SelectButton label="Dates" value={range} options={RESULT_RANGES} defaultValue="all" onChange={(v) => onRange(v as FormRange)} widthClass="w-40" />
      </label>
      <p className="min-w-0 text-xs text-muted-foreground">{rangeNote(range)}</p>
    </div>
  );
}

/** The tab with its range. The range stays on screen while the answers load, and when there are none. */
export function ResultsView(props: ResultsViewProps) {
  const { range = "all", onRange } = props;
  return onRange ? (
    <div className="space-y-3">
      <Range range={range} onRange={onRange} />
      <Answers {...props} />
    </div>
  ) : (
    <Answers {...props} />
  );
}

/** The tab with no state of its own, so a test can draw each state. */
function Answers({ fields, items, counts, error, hasMore, loadingMore, onMore, onRetry, onShare, range = "all", onRange }: ResultsViewProps) {
  if (error && !items) {
    return (
      <div className="space-y-2" role="alert">
        <p className="text-sm text-destructive">{error}</p>
        <Button variant="secondary" size="sm" onClick={onRetry}>
          Try again
        </Button>
      </div>
    );
  }
  if (!items) {
    return (
      <div className="space-y-2" role="status" aria-label="Loading the answers">
        <Skeleton className="h-12 w-64" />
        <Skeleton className="h-16 w-full" />
        <Skeleton className="h-16 w-full" />
      </div>
    );
  }
  if (items.length === 0 && onRange && range !== "all") {
    return <EmptyState icon="Inbox" message={rangeEmpty(range)} action={{ label: "Show all time", icon: "CalendarDays", onClick: () => onRange("all") }} />;
  }
  if (items.length === 0) {
    return (
      <EmptyState icon="Inbox" message={RESULTS_EMPTY} hint={RESULTS_EMPTY_HINT} action={{ label: "Go to Share", icon: "Share2", onClick: onShare }} />
    );
  }
  return (
    <div className="space-y-3" data-forms-results="">
      {counts ? <Counts counts={counts} /> : null}
      <ul className="divide-y divide-border rounded-xl border border-border bg-card" aria-label="Answers, newest first">
        {items.map((item) => (
          <ResultRow key={item.id} item={item} fields={fields} />
        ))}
      </ul>
      {error ? <p className="text-xs text-destructive" role="alert">{error}</p> : null}
      {hasMore ? (
        <Button variant="secondary" size="sm" onClick={onMore} loading={loadingMore}>
          Load more
        </Button>
      ) : null}
    </div>
  );
}

export default function ResultsTab({
  form,
  onShare,
  range = "all",
  onRange,
}: {
  form: Form;
  onShare: () => void;
  range?: FormRange;
  onRange?: (range: FormRange) => void;
}) {
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<{ key: string; items: Submission[] | null; counts: SubmissionCounts | null; next: string | null; error: string | null }>({
    key: "",
    items: null,
    counts: null,
    next: null,
    error: null,
  });
  const [loadingMore, setLoadingMore] = useState(false);
  // The route sends deal counts only while the results are on. Then it also takes a range.
  const [on, setOn] = useState(false);
  const since = sinceOf(range);
  const key = `${form.id}:${since}:${attempt}`;
  useEffect(() => {
    let live = true;
    getFormsApi()
      .submissions(form.id, null, since)
      .then((page) => {
        if (!live) return;
        // A gateway that took no range gives no `since`. Then the counts are of all time, so no range shows.
        setOn(page.counts?.deals !== undefined && (!since || !!page.counts.since));
        setState({ key, items: page.items, counts: page.counts ?? null, next: page.next_cursor, error: null });
      })
      .catch((e: unknown) => live && setState({ key, items: null, counts: null, next: null, error: formsErrorMessage(e, "The answers did not load.") }));
    return () => {
      live = false;
    };
  }, [form.id, since, key]);
  const current = state.key === key ? state : null;

  async function more() {
    if (!current?.next) return;
    setLoadingMore(true);
    try {
      const page = await getFormsApi().submissions(form.id, current.next, since);
      setState((s) => (s.key === key ? { ...s, items: [...(s.items ?? []), ...page.items], next: page.next_cursor, error: null } : s));
    } catch (e) {
      setState((s) => (s.key === key ? { ...s, error: formsErrorMessage(e, "The next answers did not load.") } : s));
    } finally {
      setLoadingMore(false);
    }
  }

  return (
    <ResultsView
      fields={form.fields}
      items={current?.items ?? null}
      counts={current?.counts ?? null}
      error={current?.error ?? null}
      hasMore={!!current?.next}
      loadingMore={loadingMore}
      onMore={() => void more()}
      onRetry={() => setAttempt((n) => n + 1)}
      onShare={onShare}
      range={range}
      onRange={on ? onRange : undefined}
    />
  );
}
