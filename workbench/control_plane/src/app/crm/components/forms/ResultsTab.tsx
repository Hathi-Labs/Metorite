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
 * A CRM admin can run a failed answer again (UX-1b2, task 5568). The route says who may (`can_retry`). The bell
 * opens the tab with the failed answers only (`failedOnly`), and the newest one is open.
 *
 * Everything a visitor typed (answers, page address) is outside data. It is drawn
 * as plain text. No HTML is made from it, and no address becomes a link.
 */

import { useEffect, useRef, useState } from "react";

import { EmptyState } from "@/components/EmptyState";
import { StatusChip } from "@/components/StatusChip";
import Button from "@/components/ui/Button";
import SelectButton from "@/components/ui/SelectButton";
import { Skeleton } from "@/components/ui/Skeleton";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { useToast } from "@/components/ui/Toast";
import { getFormsApi } from "../../lib/forms/formsApi";
import { codeOfError, formsErrorMessage } from "../../lib/forms/formsErrors";
import {
  answerRows,
  outcomeAccent,
  outcomeLabel,
  pageText,
  rangeEmpty,
  rangeNote,
  recordLink,
  isDayOld,
  RESULT_RANGES,
  retryWords,
  sinceOf,
  whenText,
  whoOf,
} from "../../lib/forms/resultsModel";
import type { FormRange } from "../../lib/urlState";
import type { Form, FormField, Retried, Submission, SubmissionCounts } from "../../lib/forms/types";

export const RESULTS_EMPTY = "No answers yet.";
export const RESULTS_EMPTY_HINT = "Answers show here when a visitor sends the form. Share the form to start.";
export const FAILED_LINE = "This answer did not reach your CRM. Nothing is lost.";
export const OLD_DEAL_WORDS = "This makes a new deal. Check that nobody made one by hand.";
export const FAILED_ONLY = "Showing the failed answers only.";
export const NO_FAILED = "No failed answers.";
export const NO_FAILED_HINT = "Each answer of this form reached your CRM, or is being tried now.";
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
export function ResultRow({
  item,
  fields,
  defaultOpen = false,
  onTryAgain,
  makesDeal = false,
}: {
  item: Submission;
  fields: readonly FormField[];
  defaultOpen?: boolean;
  /** Run the failed answer again. Absent: the member may not. It answers the words of a refusal, or null. */
  onTryAgain?: (id: string) => Promise<string | null>;
  /** The form makes a deal, so an old answer asks first: somebody may have made the deal by hand. */
  makesDeal?: boolean;
}) {
  const [trying, setTrying] = useState(false);
  const [said, setSaid] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);
  const retry = item.outcome === "failed" ? onTryAgain : undefined;
  function run() {
    setAsking(false);
    if (!retry) return;
    setTrying(true);
    setSaid(null);
    void retry(item.id).then((words) => {
      setSaid(words);
      setTrying(false);
    });
  }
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
      {retry ? (
        <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1.5" data-forms-failed="">
          <Button
            variant="secondary"
            size="sm"
            icon="RotateCw"
            loading={trying}
            aria-label={`Try again: ${whoOf(fields, item.answers)}`}
            onClick={() => (makesDeal && isDayOld(item.created_at) ? setAsking(true) : run())}
          >
            Try again
          </Button>
          <p className={`min-w-0 text-xs ${said ? "text-destructive" : "text-muted-foreground"}`} role={said ? "alert" : undefined}>
            {said ?? FAILED_LINE}
          </p>
          <ConfirmDialog
            open={asking}
            title="Try this old answer again?"
            body={OLD_DEAL_WORDS}
            confirmLabel="Try again"
            confirmVariant="primary"
            icon="RotateCw"
            onConfirm={run}
            onCancel={() => setAsking(false)}
          />
        </div>
      ) : null}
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
  /** The first answers load, so nobody knows yet whether there is a range. */
  rangePending?: boolean;
  /** The failed answers only. `onAll` shows each answer. */
  failedOnly?: boolean;
  onAll?: () => void;
  onTryAgain?: (id: string) => Promise<string | null>;
  makesDeal?: boolean;
};

/** The dates of the results: the choice, and what it counts. */
function Range({ range, onRange }: { range: FormRange; onRange: (range: FormRange) => void }) {
  const note = rangeNote(range);
  return (
    <div className="flex flex-col gap-x-3 gap-y-1.5 @md:flex-row @md:items-center" data-forms-range="">
      <label className="flex shrink-0 items-center gap-2 text-xs text-muted-foreground">
        Dates
        <SelectButton label="Dates" value={range} options={RESULT_RANGES} defaultValue="all" onChange={(v) => onRange(v as FormRange)} widthClass="w-40" />
      </label>
      {note ? <p className="min-w-0 text-xs text-muted-foreground">{note}</p> : null}
    </div>
  );
}

/**
 * The tab with its range. The range stays on screen while the answers load, and
 * when there are none. The first load holds its space, so nothing moves down.
 */
export function ResultsView(props: ResultsViewProps) {
  const { range = "all", onRange, rangePending = false } = props;
  const root = useRef<HTMLDivElement | null>(null);
  // "Show all time" goes when the member presses it. The focus then goes to the Dates control.
  const pick = onRange
    ? (next: FormRange) => {
        onRange(next);
        root.current?.querySelector<HTMLElement>("[data-forms-range] button")?.focus();
      }
    : undefined;
  return (
    <div ref={root} className="space-y-3">
      {pick ? (
        <Range range={range} onRange={pick} />
      ) : rangePending ? (
        <div data-forms-range-pending="" aria-hidden="true">
          <Skeleton className="h-7 w-52 rounded-full pointer-coarse:h-11" />
        </div>
      ) : null}
      <Answers {...props} onRange={pick} />
    </div>
  );
}

/** The tab with no state of its own, so a test can draw each state. */
function Answers({ fields, items, counts, error, hasMore, loadingMore, onMore, onRetry, onShare, range = "all", onRange, failedOnly = false, onAll, onTryAgain, makesDeal }: ResultsViewProps) {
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
    return <EmptyState icon="Inbox" message={rangeEmpty(range, failedOnly)} action={{ label: "Show all time", icon: "CalendarDays", onClick: () => onRange("all") }} />;
  }
  if (items.length === 0 && failedOnly) {
    return <EmptyState icon="CircleCheck" message={NO_FAILED} hint={NO_FAILED_HINT} action={onAll ? { label: "Show all answers", onClick: onAll } : undefined} />;
  }
  if (items.length === 0) {
    return (
      <EmptyState icon="Inbox" message={RESULTS_EMPTY} hint={RESULTS_EMPTY_HINT} action={{ label: "Go to Share", icon: "Share2", onClick: onShare }} />
    );
  }
  return (
    <div className="space-y-3" data-forms-results="">
      {counts && !failedOnly ? <Counts counts={counts} /> : null}
      {counts && failedOnly && !hasMore ? (
        <p className="text-sm font-medium text-foreground">
          {items.length} of {new Intl.NumberFormat("en-US").format(counts.total)} {counts.total === 1 ? "answer" : "answers"}
        </p>
      ) : null}
      {failedOnly ? (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-sm text-muted-foreground" data-forms-failed-only="">
          <p>{FAILED_ONLY}</p>
          {onAll ? (
            <Button variant="secondary" size="sm" onClick={onAll}>
              Show all answers
            </Button>
          ) : null}
        </div>
      ) : null}
      <ul className="divide-y divide-border rounded-xl border border-border bg-card" aria-label={failedOnly ? "Failed answers, newest first" : "Answers, newest first"}>
        {items.map((item, n) => (
          <ResultRow key={item.id} item={item} fields={fields} defaultOpen={failedOnly && n === 0} onTryAgain={onTryAgain} makesDeal={makesDeal} />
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
  failedOnly = false,
  onAll,
}: {
  form: Form;
  onShare: () => void;
  range?: FormRange;
  onRange?: (range: FormRange) => void;
  failedOnly?: boolean;
  onAll?: () => void;
}) {
  const toast = useToast();
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<{ key: string; items: Submission[] | null; counts: SubmissionCounts | null; next: string | null; error: string | null; canRetry?: boolean }>({
    key: "",
    items: null,
    counts: null,
    next: null,
    error: null,
  });
  const [loadingMore, setLoadingMore] = useState(false);
  // The route sends deal counts only while the results are on. Then it also takes a range. Null: not known yet.
  const [on, setOn] = useState<boolean | null>(null);
  const since = sinceOf(range);
  const key = `${form.id}:${since}:${attempt}:${failedOnly ? "failed" : "all"}`;
  useEffect(() => {
    let live = true;
    getFormsApi()
      .submissions(form.id, null, failedOnly, since)
      .then((page) => {
        if (!live) return;
        // A gateway that took no range gives no `since`. Then the counts are of all time, so no range shows.
        setOn(page.counts?.deals !== undefined && (!since || !!page.counts.since));
        setState({ key, items: page.items, counts: page.counts ?? null, next: page.next_cursor, error: null, canRetry: page.can_retry === true });
      })
      .catch((e: unknown) => live && setState({ key, items: null, counts: null, next: null, error: formsErrorMessage(e, "The answers did not load.") }));
    return () => {
      live = false;
    };
  }, [form.id, failedOnly, since, key]);
  const current = state.key === key ? state : null;

  async function more() {
    if (!current?.next) return;
    setLoadingMore(true);
    try {
      const page = await getFormsApi().submissions(form.id, current.next, failedOnly, since);
      setState((s) => (s.key === key ? { ...s, items: [...(s.items ?? []), ...page.items], next: page.next_cursor, error: null } : s));
    } catch (e) {
      setState((s) => (s.key === key ? { ...s, error: formsErrorMessage(e, "The next answers did not load.") } : s));
    } finally {
      setLoadingMore(false);
    }
  }

  /** Run one failed answer again. The row takes the new status in its place. It answers the words of a refusal, or null. */
  async function tryAgain(id: string): Promise<string | null> {
    try {
      const out: Retried = await getFormsApi().retrySubmission(form.id, id);
      setState((s) => (s.key === key ? { ...s, items: s.items?.map((i) => (i.id === id ? { ...i, outcome: out.outcome, record: out.record } : i)) ?? null } : s));
      const words = retryWords(out);
      if (!words.worked) return words.text;
      toast.show({ key: "crm:forms", variant: "success", title: words.text });
      return null;
    } catch (e) {
      // Another try got there first. Read the answers again, so the row says what it did.
      if (codeOfError(e) === "not_failed") {
        toast.show({ key: "crm:forms", variant: "error", title: formsErrorMessage(e) });
        setAttempt((n) => n + 1);
        return null;
      }
      return formsErrorMessage(e, "The answer did not run again. Try again.");
    }
  }

  return (
    <ResultsView
      failedOnly={failedOnly}
      onAll={onAll}
      onTryAgain={current?.canRetry ? tryAgain : undefined}
      makesDeal={form.target === "deal"}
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
      rangePending={on === null && !!onRange && !current}
    />
  );
}
