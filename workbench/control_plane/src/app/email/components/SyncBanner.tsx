"use client";

/**
 * The sync banner under the header of the email page (WS-17 EM-S9,
 * `email_app_master_plan.md` §14.4.6 and §14.6.9, D-EM-58).
 *
 * One row for each mailbox whose import writes progress, in view or not. Each
 * row names its mailbox with `MailboxChip`, says that the sync still runs, and
 * shows a percent (`ProgressBar`) or a count. Before the first phase it reads
 * "Starting sync", with no bar and no count. A row goes away when its phase
 * ends. It replaces `FirstSyncBanner`.
 *
 * `syncBanners` in `lib/onboarding.ts` decides each row, and this file only
 * draws them. The page's first-sync poll re-reads `GET /email/accounts`, so
 * the banner has no request of its own.
 *
 * ⚠️ Only the phase line of each row is a live region (`role="status"`).
 * The count changes at each poll, and a live region over it would speak
 * every five seconds. `OnboardingPanel` keeps the same rule. The line holds
 * the address of its mailbox in an `sr-only` span, so the announcement names
 * the mailbox.
 *
 * HIST-3 (task 5264, §14.4.5b): the run of older mail draws a row of the
 * same shape, "Importing older mail", with its count and Stop. When the run
 * ends, an end row says how: done, stopped, or the storage limit. It links
 * to the storage settings of the mailbox, and the member dismisses it.
 *
 * EM-S11 (D-EM-73, §14.4.6b): a run of the rules over older mail draws a row
 * of the same shape, "Sorting with your rules", with its count. When the run
 * ends, a line says how, and the member closes it. A line of a run that is
 * done links to the History of AI settings.
 *
 * ⚠️ `bg-card`, not a `bg-primary/5` tint. In light mode the empty track of
 * the bar (`bg-muted`) vanishes on that tint (visual review, 2026-10-02).
 */

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import ProgressBar from "@/components/ui/ProgressBar";
import {
  HISTORY_END_LINES,
  HISTORY_STOP,
  HISTORY_STORAGE_LINK,
  type HistoryEndKind,
} from "../lib/mailHistory";
import {
  SORT_PROGRESS_LABEL,
  SYNC_BANNER_LABEL,
  SYNC_BANNER_REGION,
  type SyncBannerRow,
} from "../lib/onboarding";
import { endRun, SORT_HISTORY_LINK, sortEndLine, type SortEnd } from "../lib/sortRun";
import type { EmailAccount } from "../lib/types";
import { MailboxChip } from "./MailboxChip";

type Mailbox = Pick<EmailAccount, "id" | "emailAddress" | "colorSlot" | "displayLabel">;

/** The icon of each end of a run of older mail. */
const END_ICONS: Record<HistoryEndKind, string> = {
  done: "CheckCircle2",
  stopped: "CircleStop",
  limit: "AlertTriangle",
};

/** The icon and the tone of each end of a run of the rules (EM-S11). */
const SORT_END_LOOK: Record<SortEnd["kind"], { icon: string; tone: string }> = {
  done: { icon: "CheckCircle2", tone: "text-success" },
  swept: { icon: "CheckCircle2", tone: "text-success" },
  nothing: { icon: "CheckCircle2", tone: "text-success" },
  unavailable: { icon: "AlertTriangle", tone: "text-warning" },
  failed: { icon: "AlertTriangle", tone: "text-warning" },
  stopped: { icon: "CircleStop", tone: "text-muted-foreground" },
};

/** A sweep that labelled some mail and failed on other mail is no success. */
function sortEndLook(end: SortEnd) {
  return end.kind === "swept" && end.failed > 0 ? SORT_END_LOOK.unavailable : SORT_END_LOOK[end.kind];
}

/** "See what changed" draws only for a run that changed something. */
function changedMail(end: SortEnd): boolean {
  return end.kind === "done" || (end.kind === "swept" && end.labelled > 0);
}

export function SyncBanner<A extends Mailbox>({
  rows,
  onStop,
  stopping,
  ends = [],
  onStorage,
  onDismissEnd,
  sortEnds = [],
  onSortHistory,
  onDismissSortEnd,
  signInStepFor,
}: {
  rows: ReadonlyArray<SyncBannerRow<A>>;
  /** Stop of a run of older mail (HIST-3). Absent draws no Stop. */
  onStop?: (account: A) => void;
  /** The ids whose Stop is in flight. */
  stopping?: ReadonlySet<string>;
  /** The runs of older mail that ended since the page opened (HIST-3). */
  ends?: ReadonlyArray<{ account: A; kind: HistoryEndKind }>;
  /** Opens the storage settings of a mailbox. */
  onStorage?: (account: A) => void;
  onDismissEnd?: (account: A) => void;
  /** The runs of the rules that ended while the page watched (EM-S11). */
  sortEnds?: ReadonlyArray<{ account: A; end: SortEnd }>;
  /** Opens the History of AI settings for a mailbox. */
  onSortHistory?: (account: A) => void;
  onDismissSortEnd?: (account: A, end: SortEnd) => void;
  /** The step after a refused sign-in of a mailbox (`sortSignInStep`). */
  signInStepFor?: (account: A, end: SortEnd) => string;
}) {
  if (rows.length === 0 && ends.length === 0 && sortEnds.length === 0) return null;
  return (
    <section
      aria-label={SYNC_BANNER_REGION}
      className="flex flex-col gap-1.5 border-b border-border bg-card px-3 py-2 flex-shrink-0"
    >
      {rows.map(({ account, phase, line, percent, detail }) => (
        <div
          key={account.id}
          data-sync-row={account.id}
          className="flex flex-wrap items-center gap-x-3 gap-y-1"
        >
          {/* A row with Stop takes a whole line on a phone, so its words do
              not truncate beside the count and the button (HIST-3). A sweep
              row has a count and no bar, so it does the same (EM-S11b). */}
          <div
            className={`flex min-w-0 flex-1 items-center gap-1.5 ${(phase === "history" && onStop) || phase === "cleaning" ? "basis-full sm:basis-auto" : ""}`}
          >
            <Icon name="RefreshCw" size={12} className="flex-shrink-0 animate-spin text-primary" aria-hidden />
            <MailboxChip account={account} />
            {/* The address is in the live text, hidden from the eye, so a
                screen reader hears "<address>: Importing mail". The chip
                beside it shows the mailbox to the eye. */}
            <p role="status" className="truncate text-xs font-medium text-foreground">
              <span className="sr-only">{account.emailAddress}: </span>
              {line}
            </p>
          </div>
          {percent === null ? (
            // "Starting sync" has no count yet, so it draws no detail.
            detail !== "" && <p className="text-[11px] text-muted-foreground">{detail}</p>
          ) : (
            <div className="w-full sm:w-64">
              <ProgressBar
                percent={percent}
                label={`${phase === "sorting" ? SORT_PROGRESS_LABEL : SYNC_BANNER_LABEL}, ${account.emailAddress}`}
                detail={detail}
              />
            </div>
          )}
          {phase === "history" && onStop ? (
            <Button
              variant="secondary"
              size="sm"
              icon="CircleStop"
              loading={stopping?.has(account.id) ?? false}
              onClick={() => onStop(account)}
              aria-label={`${HISTORY_STOP}, ${account.emailAddress}`}
            >
              {HISTORY_STOP}
            </Button>
          ) : null}
        </div>
      ))}
      {ends.map(({ account, kind }) => (
        <div
          key={`end-${account.id}`}
          data-history-end={kind}
          className="flex flex-wrap items-center gap-x-3 gap-y-1"
        >
          <div className="flex min-w-0 flex-1 basis-full items-center gap-1.5 sm:basis-auto">
            <Icon
              name={END_ICONS[kind]}
              size={12}
              className={`flex-shrink-0 ${kind === "limit" ? "text-warning" : kind === "done" ? "text-success" : "text-muted-foreground"}`}
              aria-hidden
            />
            <MailboxChip account={account} />
            <p role="status" className="truncate text-xs font-medium text-foreground">
              <span className="sr-only">{account.emailAddress}: </span>
              {HISTORY_END_LINES[kind]}
            </p>
          </div>
          {onStorage ? (
            <Button variant="text" size="sm" onClick={() => onStorage(account)}>
              {HISTORY_STORAGE_LINK}
            </Button>
          ) : null}
          {onDismissEnd ? (
            <Button
              variant="ghost"
              size="icon-xs"
              icon="X"
              aria-label={`Dismiss, ${account.emailAddress}`}
              onClick={() => onDismissEnd(account)}
            />
          ) : null}
        </div>
      ))}
      {sortEnds.map(({ account, end }) => (
        <div
          key={`sort-end-${account.id}-${endRun(end)}`}
          data-sort-end={end.kind}
          className="flex flex-wrap items-center gap-x-3 gap-y-1"
        >
          {/* The line is a sentence or two, so it wraps and never cuts. On a
              phone only the line with the link takes the whole width, so each
              other line keeps its close button beside it. From `sm` the line
              takes its own width, so the link stays beside the sentence. */}
          <div
            className={`flex min-w-0 items-start gap-1.5 ${changedMail(end) ? "basis-full sm:basis-auto" : "flex-1 basis-0 sm:flex-initial sm:basis-auto"}`}
          >
            {/* The icon and the chip sit on the first line of the sentence:
                each box is as tall as one line of `text-xs`. */}
            <span className="flex h-4 flex-shrink-0 items-center">
              <Icon
                name={sortEndLook(end).icon}
                size={12}
                className={sortEndLook(end).tone}
                aria-hidden
              />
            </span>
            <span className="flex h-4 flex-shrink-0 items-center">
              <MailboxChip account={account} />
            </span>
            <p role="status" className="min-w-0 text-xs font-medium text-foreground">
              <span className="sr-only">{account.emailAddress}: </span>
              {sortEndLine(end, { signInStep: signInStepFor?.(account, end) })}
            </p>
          </div>
          {changedMail(end) && onSortHistory ? (
            <Button variant="text" size="none" className="text-xs underline" onClick={() => onSortHistory(account)}>
              {SORT_HISTORY_LINK}
            </Button>
          ) : null}
          {onDismissSortEnd ? (
            <Button
              variant="ghost"
              size="icon-xs"
              icon="X"
              className="ml-auto"
              aria-label={`Dismiss, ${account.emailAddress}`}
              onClick={() => onDismissSortEnd(account, end)}
            />
          ) : null}
        </div>
      ))}
    </section>
  );
}
