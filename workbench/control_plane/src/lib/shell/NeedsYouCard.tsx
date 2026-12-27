"use client";

/**
 * "Needs you" — My Day's first card (`navigation_shell.md` §4.5 and §7.2).
 *
 * It draws the one needs feed, grouped in the server's order: Overdue,
 * Waiting for your approval, Due today, From your projects, Waiting for your
 * reply. The first seven rows show, and "Show all" opens the rest in place.
 *
 * The approval group is the "Waiting for you" card of §4.5, folded in here
 * for the reason the reply rows are (NS-3 slice C). Only an org admin who
 * holds `approvals` gets it (owner decision, 2026-10-10). The server and
 * `useNeedsYou` both apply that test. At most five approval rows show before
 * "Show all". A row opens Approvals and has no act, because approving runs
 * an outward write.
 *
 * ⚠️ It holds the email "needs reply" rows too. §4.5 first named a separate
 * "Needs reply" card. One thread in two cards teaches the eye to skip both,
 * so the reply rows are this card's last group (the spec records the call).
 *
 * A row opens its app at `href`. A row with an act carries ONE quiet button,
 * and the act runs through the owning app's own code (`needs.ts`). The row
 * leaves at once. A done is the My Tasks store's gesture, so a parent with
 * open subtasks asks first and Undo is the store's own. A failure brings the
 * row back with a short error.
 *
 * Only the overdue tone is coloured, and it comes from `statusAccent.ts`.
 *
 * **The shell's bell draws the SAME list** (NS-6, `ShellBell.tsx`). This file
 * holds the list once, `NeedsList`, and the card and the bell's panel both
 * render it. So the groups, the rows and the acts cannot drift between the
 * two. The rows an act took off live in one store, `needsActs.ts`, shared
 * by every reader of the feed, so a Done in the bell leaves My Day's card at
 * once. Fences: `shellBell.test.ts` and `needsActs.test.ts`.
 */
import Link from "next/link";
import { useCallback, useEffect, useId, useMemo, useState, useSyncExternalStore } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { isSecondPress } from "@/lib/repeatPress";
import { accentForHue } from "@/lib/statusAccent";
import { useCachedResource } from "@/lib/useCachedResource";

import { CardError, HomeCard, rowMover } from "./HomeCard";
import ReminderActs from "./ReminderActs";
import type { InstallNeed } from "./packageManifest";
import { rowOfNeeds } from "./reminderActions";
import { isReminderKind } from "./reminderKinds";
import { appIcon, emptyNeedsLine, failedLines, keepApprovals, rowTime, shownNeeds } from "./myDay";
import { type NeedsApp, type NeedsFeed, type NeedsItem, countsByApp, fetchNeeds, floorApps, needsKey, runAct } from "./needs";
import {
  EMPTY_ACTS,
  acquireReader,
  actsSnapshot,
  pruneActs,
  removeRow,
  setRowError,
  subscribeActs,
} from "./needsActs";

const DANGER = accentForHue("red");

export interface NeedsYou {
  /** The feed's rows, minus the ones an act just removed. */
  items: NeedsItem[] | undefined;
  /** The count for the summary line, minus the removed rows. */
  count: number | undefined;
  /**
   * Every row the sources gave before the feed's own cut (`total`), minus
   * the removed rows. The bell's badge reads it. It is `count` or more.
   */
  total: number | undefined;
  sources: NeedsFeed["sources"];
  /**
   * The rows that need the member in each app, by `total` semantics, less
   * the removed rows (`countsByApp`). Only a source that answered `ok` has
   * an entry. The sidebar's rows read it.
   */
  byApp: Partial<Record<NeedsApp, number>>;
  /** The apps whose `byApp` count is a floor: "15 or more" (`floorApps`). */
  floors: ReadonlySet<NeedsApp>;
  loading: boolean;
  error: string | null;
  refresh: () => void;
  errors: Readonly<Record<string, string>>;
  act: (item: NeedsItem, from: HTMLElement | null) => void;
}

/**
 * The feed and its optimistic acts. My Day calls it once and hands it down,
 * so the summary line, this card and Next actions read ONE answer. The
 * shell's bell calls it too. The cache key is the same (`needsKey`), and the
 * removed rows are the one store above, so the two stay in step.
 */
export function useNeedsYou(
  enabled: boolean,
  /** An org admin with `approvals` (`seesApprovals`). The server applies it too. */
  approvals = false,
  /**
   * At most one read in this many ms because of a write elsewhere. The
   * sidebar passes it (`useNavNeeds`), because it is mounted on every page.
   * My Day and the bell pass none, so they read as before.
   */
  wakeEveryMs?: number,
): NeedsYou {
  const feed = useCachedResource<NeedsFeed>(enabled ? needsKey() : null, () => fetchNeeds(), { wakeEveryMs });
  const { removed, errors } = useSyncExternalStore(subscribeActs, actsSnapshot, () => EMPTY_ACTS);

  // Count this reader (`needsActs.ts` rule 1). The sidebar is a reader on
  // every page, so the marks end by rules 2 and 3 in practice.
  useEffect(() => acquireReader(), []);

  // A new answer from the server forgets each mark it no longer holds, and
  // each mark older than the hold window (`needsActs.ts` rules 2 and 3).
  // Without this, a task reopened in Projects would stay hidden here.
  useEffect(() => {
    if (feed.data) pruneActs(feed.data.items.map((i) => i.id));
  }, [feed.data]);

  // A done is the My Tasks store's own gesture: it may ask the subtask
  // question first, its Undo is the store's toast (`UndoToast`, mounted by
  // My Day, or `UndoToastFallback` by the bell's host), and its failure
  // arrives as `syncFailure` (`markDoneFromHome`).
  const act = useCallback((item: NeedsItem, from: HTMLElement | null) => {
    void runAct(item, rowMover(item.id, removeRow, setRowError, from));
  }, []);

  const items = useMemo(
    () => (feed.data ? keepApprovals(feed.data.items, approvals).filter((i) => !removed.has(i.id)) : undefined),
    [feed.data, removed, approvals],
  );
  const gone = feed.data ? feed.data.items.length - (items?.length ?? 0) : 0;
  const byApp = useMemo(
    () => (feed.data && items ? countsByApp(feed.data, items, approvals) : {}),
    [feed.data, items, approvals],
  );
  const floors = useMemo(
    () => (feed.data ? floorApps(feed.data, approvals) : new Set<NeedsApp>()),
    [feed.data, approvals],
  );
  return {
    items,
    count: feed.data ? Math.max(0, feed.data.count - gone) : undefined,
    total: feed.data ? Math.max(0, feed.data.total - gone) : undefined,
    sources: feed.data?.sources ?? {},
    byApp,
    floors,
    loading: feed.loading,
    error: feed.error,
    refresh: feed.refresh,
    errors,
    act,
  };
}

export default function NeedsYouCard({
  needs,
  now,
  first,
  className = "",
}: {
  needs: NeedsYou;
  /** The page's clock, by the minute. A render reads no clock itself. */
  now: Date | null;
  /** The group the member's preset puts first (NS-7), such as replies. */
  first?: string;
  className?: string;
}) {
  return (
    <HomeCard title="Needs you" icon="Bell" testId="needs-you" className={className}>
      <NeedsList needs={needs} now={now} first={first} />
    </HomeCard>
  );
}

/**
 * THE list of what needs the member: the groups, the rows, their acts, the
 * empty line and the caveat. My Day's card and the shell bell's panel both
 * render it, so they show the same rows (NS-6).
 */
export function NeedsList({
  needs,
  now,
  first,
  extra,
}: {
  needs: NeedsYou;
  /** The page's clock, by the minute. A render reads no clock itself. */
  now: Date | null;
  /**
   * The group the member's preset puts first (NS-7). My Day's card passes
   * it. The bell's panel does not, so it keeps the server's order.
   */
  first?: string;
  /**
   * Setup rows that installs give (PKG-6b). The bell's panel passes them and
   * My Day's card does not. They draw above the feed's groups. With none,
   * the list is the one it was.
   */
  extra?: readonly InstallNeed[];
}) {
  const [expanded, setExpanded] = useState(false);
  // The card and the bell's panel can both be on screen, so each list names
  // its group labels with its own prefix.
  const uid = useId();

  let body: React.ReactNode;
  if (needs.items === undefined) {
    body = needs.loading ? (
      <SkeletonRows count={4} className="px-2 py-1" />
    ) : (
      <CardError message="What needs you could not load." onRetry={needs.refresh} />
    );
  } else if (needs.items.length === 0 && extra && extra.length > 0) {
    // Setup rows are things that need the member, so "Nothing needs you" would lie.
    body = null;
  } else if (needs.items.length === 0) {
    body = (
      <div className="flex items-center gap-2.5 px-2 py-4">
        <span className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full ${accentForHue("green").soft}`}>
          <Icon name="Check" size={14} className={accentForHue("green").text} />
        </span>
        <span className="text-sm text-muted-foreground">
          {emptyNeedsLine(failedLines(needs.sources).length > 0)}
        </span>
      </div>
    );
  } else {
    const { groups, hidden } = shownNeeds(needs.items, expanded, undefined, first);
    body = (
      <div className="flex flex-col gap-2">
        {groups.map((group) => (
          <div key={group.key} role="group" aria-labelledby={`${uid}-${group.key}`}>
            <div
              id={`${uid}-${group.key}`}
              className={`px-2 pt-1 pb-0.5 text-[11px] font-medium ${
                group.kind === "overdue" ? DANGER.text : "text-muted-foreground"
              }`}
            >
              {group.label}
            </div>
            <ul className="flex flex-col">
              {group.items.map((item) => (
                <NeedsRow
                  key={item.id}
                  item={item}
                  nowMs={now?.getTime() ?? null}
                  error={needs.errors[item.id]}
                  onAct={(from) => needs.act(item, from)}
                  onRefresh={needs.refresh}
                />
              ))}
            </ul>
          </div>
        ))}
        {hidden > 0 ? (
          <Button
            variant="ghost"
            size="sm"
            icon="ChevronDown"
            className="mx-2 self-start"
            onClick={() => setExpanded(true)}
          >
            Show all {needs.items.length}
          </Button>
        ) : null}
      </div>
    );
  }

  // A stale feed under a failed refresh keeps its rows, and says so.
  const stale = needs.items !== undefined && needs.error;
  const failed = failedLines(needs.sources);
  return (
    <div data-needs-list="">
      {extra && extra.length > 0 ? (
        <ul className="flex flex-col" data-needs-install="">
          {extra.map((n) => (
            <InstallNeedRow key={n.installId} need={n} />
          ))}
        </ul>
      ) : null}
      {body}
      {/* The caveat, said ONCE and where the gap is: one muted line per
          silent source, or one for a refresh that failed, and one Retry. */}
      {failed.length > 0 || stale ? (
        <div className="mt-1 flex flex-wrap items-center justify-between gap-x-3 gap-y-1 px-2 pb-1">
          <div className="flex min-w-0 flex-col gap-0.5">
            {failed.map((line) => (
              <p key={line} className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <Icon name="Info" size={12} className="shrink-0" />
                {line}
              </p>
            ))}
            {stale ? (
              <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <Icon name="Info" size={12} className="shrink-0" />
                Could not refresh this list.
              </p>
            ) : null}
          </div>
          <Button variant="text" size="none" icon="RefreshCw" onClick={needs.refresh} className="min-h-8 gap-1 text-xs font-medium">
            Retry
          </Button>
        </div>
      ) : null}
    </div>
  );
}

/**
 * One "Finish setting up" row for an install (PKG-6b). It has the look of a
 * feed row and no act. It links to the setup page. `installNeeds` makes no row
 * without a setup page.
 */
export function InstallNeedRow({ need }: { need: InstallNeed }) {
  const inner = (
    <>
      <span className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-md ${accentForHue("amber").soft} ${accentForHue("amber").text}`}>
        <Icon name="Box" size={14} />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm text-foreground">{need.title}</span>
      </span>
    </>
  );
  const row = "flex min-w-0 flex-1 items-center gap-3 rounded-lg py-1.5 pl-2";
  return (
    <li data-install-need={need.installId}>
      <div className="flex min-h-11 items-center gap-2 rounded-lg pr-1 hover:bg-secondary/60 tech-transition">
        <Link href={need.href} className={row}>
          {inner}
        </Link>
      </div>
    </li>
  );
}

function NeedsRow({
  item,
  nowMs,
  error,
  onAct,
  onRefresh,
}: {
  item: NeedsItem;
  /** `null` before the client clock exists: the row then prints no time. */
  nowMs: number | null;
  error?: string;
  onAct: (from: HTMLElement) => void;
  /** The list reads again after a reminder write. */
  onRefresh: () => void;
}) {
  const time = nowMs === null ? "" : rowTime(item, nowMs);
  // RX-3: a reminder that waits on the member has Done and Snooze in place.
  const reminder = rowOfNeeds(item);
  return (
    <li>
      <div className="flex min-h-11 items-center gap-2 rounded-lg pr-1 hover:bg-secondary/60 tech-transition">
        <Link href={item.href} className="flex min-w-0 flex-1 items-center gap-3 rounded-lg py-1.5 pl-2">
          {/* A reminder wears the Bell, not the Calendar's icon (RX-3). */}
          <span
            className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-md ${
              reminder ? `${accentForHue("amber").soft} ${accentForHue("amber").text}` : "bg-secondary text-muted-foreground"
            }`}
          >
            <Icon name={isReminderKind(item.kind) ? "Bell" : appIcon(item.app)} size={14} />
          </span>
          <span className="min-w-0 flex-1">
            <span className="block truncate text-sm text-foreground">{item.title}</span>
            {item.detail || time ? (
              <span className="block truncate text-xs text-muted-foreground">
                {item.detail}
                {item.detail && time ? " · " : null}
                {time ? <span className={item.kind === "overdue" ? DANGER.text : undefined}>{time}</span> : null}
              </span>
            ) : null}
          </span>
        </Link>
        {/* On a phone the act is its icon alone, so the title keeps the row's
            width. The name stays whole for a screen reader at every size. */}
        {reminder ? (
          <ReminderActs row={reminder} refresh={onRefresh} quiet />
        ) : item.act === "done" ? (
          <Button variant="ghost" size="sm" icon="Check" data-row-act="" onClick={(e) => { if (!isSecondPress(e)) onAct(e.currentTarget); }} aria-label={`Mark ${item.title} done`} className="min-h-9 min-w-9">
            <span className="hidden sm:inline">Done</span>
          </Button>
        ) : item.act === "read" ? (
          <Button variant="ghost" size="sm" icon="CheckCheck" data-row-act="" onClick={(e) => { if (!isSecondPress(e)) onAct(e.currentTarget); }} aria-label={`Mark ${item.title} read`} className="min-h-9 min-w-9">
            <span className="hidden sm:inline">Mark read</span>
          </Button>
        ) : null}
      </div>
      {error ? (
        <p role="alert" className={`px-2 pb-1 pl-12 text-xs ${DANGER.text}`}>
          {error}
        </p>
      ) : null}
    </li>
  );
}
