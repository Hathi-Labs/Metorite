"use client";

/**
 * Organisation → Usage (ORG-USAGE-1).
 *
 * Owning spec: `project-docs/specs/launch_surface.md` §12 (D273).
 *
 * One row for each member of the roster, with five counts over the last 7
 * days in India: days active, questions asked, AI used, apps used and last
 * active. A member with no activity gets a row of zeros. Above the table, the
 * company line, the ONLY place a rupee value shows. Under it, the rest line,
 * so the AI column adds up to the company total.
 *
 * The interaction: an admin opens Organisation and picks Usage. They see the
 * counts of each member for the last 7 days. A click on a column header sorts
 * by that column, and a second click turns the order round. On a phone, each
 * member is one stacked row, and the sort pills above the list do the same.
 *
 * The range (ORG-USAGE-2d): the admin picks a start day and an end day. When
 * both pass the check, the table reads that range, and the heading names its
 * days. "Last 7 days" goes back to the default. Download CSV saves the file of
 * the range in the inputs, with the name that the server chose. A bad range
 * shows its reason under the inputs, sends no request, and keeps the last
 * table. A day that is still being typed shows no reason. A good range reads
 * after the inputs are quiet for a short time, or when an input loses focus
 * (fix round 2, `lib/rangeSender.ts`). The reason of a bad range waits for
 * the same quiet time, a blur or Download, so it does not flash while the
 * admin types (fix round 3).
 *
 * ## Rules of this surface
 *
 * 1. **Counts only.** The read holds no message, no title and no tool text.
 * 2. **No mark on a person.** No colour, badge or rank marks a person as low
 *    or high (§12.5 rule 4). The table opens sorted by name. The one filter,
 *    "Not active this week", is the owner's (§12.2).
 * 3. **One set of people.** The line, the filter and the empty notice count
 *    the members with status `active`. An invited or a suspended member keeps
 *    a row, under the set, muted and labelled, and no count holds it.
 * 4. **"Not available" is not a zero.** When the Console gives no answer, the
 *    AI column reads "Not available", and the counts of the gateway still show.
 *
 * The rules live in `lib/usageTable.ts`, where a test reaches them.
 */

import { useEffect, useMemo, useState } from "react";

import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";
import Icon from "@/components/Icon";
import FilterPills from "@/components/FilterPills";
import { Skeleton } from "@/components/ui/Skeleton";

import {
  DEFAULT_SORT,
  SORT_LABELS,
  USAGE_COLUMNS,
  RANGE_FIRST_DAY,
  appNames,
  checkDraft,
  companyLine,
  creditCell,
  displayName,
  downloadUsageCsv,
  editRange,
  lastActiveCell,
  nextSort,
  notActive,
  periodWords,
  rangeHeading,
  rangeToday,
  restLine,
  sortUsageRows,
  splitRows,
  windowLabel,
  type UsageDownloadResult,
  type UsageRange,
  type UsageReport,
  type UsageRow,
  type UsageSortKey,
} from "./lib/usageTable";
import { createRangeSender, timerSchedule, type Schedule } from "./lib/rangeSender";

interface UsageTabProps {
  report: UsageReport | null;
  loading: boolean;
  error: string;
  onRefresh: () => void;
  /** The range of the report on screen, or null for the default 7 days. */
  range: UsageRange | null;
  /** The reason of a range that the server refused, or "". */
  rangeError: string;
  /** Read a chosen range, or the default 7 days for null. */
  onRange: (range: UsageRange | null) => void;
  /** The end day of the last default report, or "" (`rangeToday`). */
  serverToday?: string;
  /** The clock. A test injects one. Each use reads it again (fix round 1). */
  now?: () => Date;
  /** The timer of the quiet time. A test injects one (fix round 2). */
  schedule?: Schedule;
}

const NO_DOWNLOAD_FAULT: UsageDownloadResult = { message: "", range: false };

function clockNow(): Date {
  return new Date();
}

export default function UsageTab({
  report,
  loading,
  error,
  onRefresh,
  range,
  rangeError,
  onRange,
  serverToday = "",
  now = clockNow,
  schedule = timerSchedule,
}: UsageTabProps) {
  const [sort, setSort] = useState(DEFAULT_SORT);
  const [filter, setFilter] = useState("all");
  // The two inputs. Null shows the days of the report on screen.
  const [draft, setDraft] = useState<UsageRange | null>(null);
  const [downloading, setDownloading] = useState(false);
  const [download, setDownload] = useState<UsageDownloadResult>(NO_DOWNLOAD_FAULT);
  // The reason of the client check that is on screen. The sender sets it
  // after the quiet time, on blur, or on Download (fix round 3).
  const [shownReason, setShownReason] = useState("");
  // One sender for each mount. A read that waits dies with the tab.
  const [sender] = useState(() => createRangeSender(setShownReason, schedule));
  useEffect(() => () => sender.cancel(), [sender]);

  const groups = useMemo(() => {
    if (!report) return { members: [], others: [] };
    const { members, others } = splitRows(report.rows);
    const shown = filter === "inactive" ? notActive(members) : members;
    return {
      members: sortUsageRows(shown, sort.key, sort.direction),
      // The filter shows the set only. The rows outside it show under "All".
      others: filter === "inactive" ? [] : sortUsageRows(others, sort.key, sort.direction),
    };
  }, [report, filter, sort]);

  if (!report && error && !loading) {
    // A fault of the first read (fix round 2): the tab stays and says so.
    return <UsageLoadError message={error} onRetry={onRefresh} />;
  }

  if (!report) {
    return (
      <div className="flex flex-col gap-4" aria-busy="true">
        <div className="rounded-xl border border-border bg-card/40 p-4">
          <h2 className="text-sm font-semibold text-foreground">Usage this week</h2>
          <p className="mt-2 text-xs text-muted-foreground">Loading the usage counts…</p>
        </div>
        <div className="flex flex-col gap-2">
          {[0, 1, 2, 3, 4].map((i) => (
            <Skeleton key={i} className="h-10 w-full" />
          ))}
        </div>
      </div>
    );
  }

  const chosen = range !== null;
  const period = periodWords(report, chosen);
  const line = companyLine(report, period);
  const rest = restLine(report);
  const idle = notActive(report.rows).length;
  const nobody = report.company.used === 0;
  const onSort = (key: UsageSortKey) => setSort(nextSort(sort, key));

  // The inputs show the draft, else the days of the report on screen. Today
  // is read at each use, so a tab open past midnight takes the new day.
  const today = rangeToday(now(), serverToday);
  const inputs = draft ?? { start: report.window.start, end: report.window.end };
  const checked = draft ? checkDraft(draft.start, draft.end, today) : null;
  const current = checked ? checked.range : inputs;
  const onEdit = (field: "start" | "end", value: string) => {
    const at = rangeToday(now(), serverToday);
    const edit = editRange(inputs, field, value, at);
    setDraft(edit.draft);
    setDownload(NO_DOWNLOAD_FAULT);
    // Both days or none: a range goes out only when both pass the check, and
    // only after the quiet time. A reason also waits for the quiet time.
    sender.edit(edit.draft, at, onRange);
  };
  const onReset = () => {
    setDraft(null);
    setDownload(NO_DOWNLOAD_FAULT);
    // "Last 7 days" applies at once, and a read that waits goes away.
    sender.cancel();
    onRange(null);
  };
  const onDownload = async () => {
    // Download acts at once: a read that waits goes out, and a reason shows.
    sender.flush();
    if (!current) return;
    // The answer belongs to this range. An edit since then makes it old.
    const asked = sender.version();
    setDownloading(true);
    const answer = await downloadUsageCsv(current);
    if (asked === sender.version()) setDownload(answer);
    setDownloading(false);
  };

  return (
    <div className="flex flex-col gap-4">
      <div className="rounded-xl border border-border bg-card/40 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-foreground">
            {chosen ? rangeHeading(report) : "Usage this week"}
          </h2>
          <div className="flex items-center gap-2">
            <span className="text-[11px] text-muted-foreground">
              {chosen ? "India time" : windowLabel(report)}
            </span>
            <Button
              variant="ghost"
              size="icon-sm"
              icon="RefreshCw"
              onClick={onRefresh}
              disabled={loading}
              title="Refresh usage"
              aria-label="Refresh usage"
            />
          </div>
        </div>
        <p className="mt-2 text-sm text-foreground" role="status">
          {line.used} · {line.questions} · {line.credits}
        </p>
        <UsageRangeBar
          start={inputs.start}
          end={inputs.end}
          today={today}
          // A download is newer than the last read: each edit clears it.
          reason={shownReason || (download.range ? download.message : "") || rangeError}
          fault={download.range ? "" : download.message}
          canReset={draft !== null || chosen}
          canDownload={current !== null}
          downloading={downloading}
          onEdit={onEdit}
          onCommit={sender.flush}
          onReset={onReset}
          onDownload={() => void onDownload()}
        />
      </div>

      {error && (
        <div className="flex items-start gap-2 rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive">
          <Icon name="AlertTriangle" size={13} className="mt-0.5 shrink-0" />
          <span className="flex-1">{error}</span>
        </div>
      )}

      {nobody && (
        <p className="text-xs text-muted-foreground">
          {chosen
            ? `No member asked a question or made a task ${period}.`
            : "No member asked a question or made a task in these 7 days."}{" "}
          Each member still has a row, so you can see who has not started.
        </p>
      )}

      {/* "Members" counts the rows of the set, the same M as the line. The
          invited and suspended rows sit apart under their own count. */}
      <FilterPills
        items={[
          { id: "all", label: "Members", count: report.company.members },
          { id: "inactive", label: `Not active ${period}`, count: idle },
        ]}
        activeId={filter}
        onChange={setFilter}
      />

      {groups.members.length === 0 && groups.others.length === 0 ? (
        <p className="text-xs text-muted-foreground">
          Each member used the app on one or more days {period}.
        </p>
      ) : (
        <>
          {/* A phone: one stacked row per member, and the sort as pills. */}
          <div className="flex flex-col gap-2 sm:hidden">
            <FilterPills
              label="Sort by"
              items={USAGE_COLUMNS.map((c) => ({
                id: c.key,
                label:
                  sort.key === c.key
                    ? `${SORT_LABELS[c.key]} ${sort.direction === "asc" ? "↑" : "↓"}`
                    : SORT_LABELS[c.key],
              }))}
              activeId={sort.key}
              onChange={(id) => onSort(id as UsageSortKey)}
            />
            {groups.members.map((row) => (
              <UsageCard key={row.email} row={row} />
            ))}
            {groups.others.length > 0 && (
              <>
                <p className="mt-2 text-[11px] text-muted-foreground">
                  {othersLabel(groups.others.length)}
                </p>
                {groups.others.map((row) => (
                  <UsageCard key={row.email} row={row} muted />
                ))}
              </>
            )}
          </div>

          {/* A wider screen: the sortable table. */}
          <div className="hidden overflow-x-auto rounded-xl border border-border sm:block">
            <table className="w-full min-w-[640px] text-xs">
              <thead className="bg-card/40">
                <tr className="border-b border-border">
                  {USAGE_COLUMNS.map((column) => (
                    <HeaderCell
                      key={column.key}
                      label={column.label}
                      numeric={column.numeric}
                      active={sort.key === column.key}
                      direction={sort.direction}
                      onSort={() => onSort(column.key)}
                      column={column.key}
                    />
                  ))}
                </tr>
              </thead>
              <tbody>
                {groups.members.map((row) => (
                  <UsageRowView key={row.email} row={row} />
                ))}
                {groups.others.length > 0 && (
                  <tr className="border-b border-border bg-card/40">
                    <th
                      scope="rowgroup"
                      colSpan={USAGE_COLUMNS.length}
                      className="px-3 py-1.5 text-left text-[11px] font-normal text-muted-foreground"
                    >
                      {othersLabel(groups.others.length)}
                    </th>
                  </tr>
                )}
                {groups.others.map((row) => (
                  <UsageRowView key={row.email} row={row} muted />
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      <div className="flex flex-col gap-1 text-[11px] text-muted-foreground">
        {rest !== null && <p>{rest}.</p>}
        <p>
          The line counts the members with status active. A question is a
          message that a member wrote in a chat, also on WhatsApp. A tap on a
          button is not a question. Days active counts the days with a question
          or a task made by hand. Last active looks back 90 days.
        </p>
        <p>
          AI used includes AI work that runs for a member in the background,
          such as the sorting of their mail. So a member can show credits with
          0 days active. A deleted chat takes its questions out of the count.
        </p>
        <p>Admins see counts only, never messages.</p>
      </div>
    </div>
  );
}

/**
 * The range bar (ORG-USAGE-2d): the two days, the reset and Download CSV. The
 * date fields are the shared `Input`, and the reason sits under them. A fault
 * of a download that is not about the range shows in the same place, but it
 * does not mark the inputs as invalid (fix round 1). When a reason and a
 * fault are both up, both show, the reason first (fix round 2).
 */
export function UsageRangeBar({
  start,
  end,
  today,
  reason,
  fault = "",
  canReset,
  canDownload,
  downloading,
  onEdit,
  onCommit = () => {},
  onReset,
  onDownload,
}: {
  start: string;
  end: string;
  today: string;
  /** A reason about the range. Only this marks the inputs as invalid. */
  reason: string;
  /** A download fault that is not about the range, or "". */
  fault?: string;
  canReset: boolean;
  canDownload: boolean;
  downloading: boolean;
  onEdit: (field: "start" | "end", value: string) => void;
  /** An input lost focus: a range that waits reads at once. */
  onCommit?: () => void;
  onReset: () => void;
  onDownload: () => void;
}) {
  const described =
    [reason ? "usage-range-reason" : "", fault ? "usage-range-fault" : ""].filter(Boolean).join(" ") ||
    undefined;
  return (
    <div className="mt-3 flex flex-col gap-1.5">
      <div className="flex flex-wrap items-end gap-2">
        <label className="flex flex-col gap-1 text-[11px] text-muted-foreground">
          Start day
          <Input
            type="date"
            inputSize="sm"
            value={start}
            min={RANGE_FIRST_DAY}
            max={today}
            onChange={(e) => onEdit("start", e.target.value)}
            onBlur={onCommit}
            aria-invalid={reason ? true : undefined}
            aria-describedby={described}
            className="w-36"
            data-usage-range="start"
          />
        </label>
        <label className="flex flex-col gap-1 text-[11px] text-muted-foreground">
          End day
          <Input
            type="date"
            inputSize="sm"
            value={end}
            min={RANGE_FIRST_DAY}
            max={today}
            onChange={(e) => onEdit("end", e.target.value)}
            onBlur={onCommit}
            aria-invalid={reason ? true : undefined}
            aria-describedby={described}
            className="w-36"
            data-usage-range="end"
          />
        </label>
        {canReset && (
          <Button variant="ghost" size="sm" onClick={onReset}>
            Last 7 days
          </Button>
        )}
        <Button
          variant="secondary"
          size="sm"
          icon="Download"
          onClick={onDownload}
          disabled={!canDownload}
          loading={downloading}
        >
          Download CSV
        </Button>
      </div>
      {reason && (
        <p id="usage-range-reason" role="alert" className="text-xs text-destructive">
          {reason}
        </p>
      )}
      {fault && (
        <p id="usage-range-fault" role="alert" className="text-xs text-destructive">
          {fault}
        </p>
      )}
    </div>
  );
}

/** The label of the muted group, with its own count. */
export function othersLabel(count: number): string {
  return `Invited or suspended · ${count}. Not counted in the line above.`;
}

/**
 * The first read failed with a fault that is not a refusal (fix round 2).
 * It says what happened, why and what to do next (DESIGN_SYSTEM.md §10), and
 * Try again reads the report again.
 */
export function UsageLoadError({
  message,
  onRetry,
  busy = false,
}: {
  message: string;
  onRetry: () => void;
  /** The read runs, so the button takes no second press. */
  busy?: boolean;
}) {
  return (
    <div className="flex flex-col gap-3 rounded-xl border border-destructive/30 bg-destructive/10 p-4">
      <div className="flex items-start gap-2 text-xs text-destructive" role="alert">
        <Icon name="AlertTriangle" size={13} className="mt-0.5 shrink-0" />
        <span className="flex-1">{message}</span>
      </div>
      <div>
        <Button size="sm" variant="secondary" icon="RefreshCw" loading={busy} onClick={onRetry}>
          Try again
        </Button>
      </div>
    </div>
  );
}

function HeaderCell({
  label,
  numeric,
  active,
  direction,
  onSort,
  column,
}: {
  label: string;
  numeric: boolean;
  active: boolean;
  direction: "asc" | "desc";
  onSort: () => void;
  column: UsageSortKey;
}) {
  return (
    <th
      scope="col"
      data-column={column}
      className={`whitespace-nowrap px-3 py-2 font-medium text-muted-foreground ${
        numeric ? "text-right" : "text-left"
      }`}
      aria-sort={active ? (direction === "asc" ? "ascending" : "descending") : "none"}
    >
      <button
        type="button"
        onClick={onSort}
        className="inline-flex items-center gap-1 rounded hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring tech-transition"
      >
        {label}
        <Icon
          name={active ? (direction === "asc" ? "ArrowUp" : "ArrowDown") : "ArrowUpDown"}
          size={12}
          className={active ? "text-foreground" : "opacity-40"}
        />
      </button>
    </th>
  );
}

function statusNote(row: UsageRow): string {
  return row.status === "active" ? "" : ` · ${row.status}`;
}

function UsageRowView({ row, muted = false }: { row: UsageRow; muted?: boolean }) {
  const ink = muted ? "text-muted-foreground" : "text-foreground";
  return (
    <tr className="border-b border-border last:border-b-0">
      <td className="max-w-[280px] px-3 py-2">
        <div className={`truncate text-sm font-medium ${ink}`} title={displayName(row)}>
          {displayName(row)}
        </div>
        <div className="truncate text-[11px] text-muted-foreground" title={row.email}>
          {row.email}
          {statusNote(row)}
        </div>
      </td>
      <td className={`px-3 py-2 text-right tabular-nums ${ink}`}>{row.days_active}</td>
      <td className={`px-3 py-2 text-right tabular-nums ${ink}`}>{row.questions}</td>
      <td
        className={`px-3 py-2 text-right tabular-nums ${
          row.credits === null ? "text-muted-foreground" : ink
        }`}
      >
        {creditCell(row.credits)}
      </td>
      <td
        className={`px-3 py-2 text-right tabular-nums ${ink}`}
        title={row.apps.length ? appNames(row.apps) : "No app this week"}
      >
        {row.apps.length}
      </td>
      <td className="whitespace-nowrap px-3 py-2 text-muted-foreground">
        {lastActiveCell(row.last_active)}
      </td>
    </tr>
  );
}

/** One member on a phone: the name, then the numbers on one line. */
function UsageCard({ row, muted = false }: { row: UsageRow; muted?: boolean }) {
  const ink = muted ? "text-muted-foreground" : "text-foreground";
  return (
    <div className="rounded-lg border border-border bg-card/40 px-3 py-2.5">
      <div className={`truncate text-sm font-medium ${ink}`} title={displayName(row)}>
        {displayName(row)}
      </div>
      <div className="truncate text-[11px] text-muted-foreground" title={row.email}>
        {row.email}
        {statusNote(row)}
      </div>
      <dl className="mt-2 grid grid-cols-3 gap-x-3 gap-y-1 text-[11px]">
        <Stat label="Days active" value={String(row.days_active)} ink={ink} />
        <Stat label="Questions" value={String(row.questions)} ink={ink} />
        <Stat label="AI used" value={creditCell(row.credits)} ink={ink} />
        <Stat
          label="Apps used"
          value={String(row.apps.length)}
          ink={ink}
          title={row.apps.length ? appNames(row.apps) : "No app this week"}
        />
        <div className="col-span-2">
          <dt className="text-muted-foreground">Last active</dt>
          <dd className="text-muted-foreground">{lastActiveCell(row.last_active)}</dd>
        </div>
      </dl>
    </div>
  );
}

function Stat({
  label,
  value,
  ink,
  title,
}: {
  label: string;
  value: string;
  ink: string;
  title?: string;
}) {
  return (
    <div title={title}>
      <dt className="text-muted-foreground">{label}</dt>
      <dd className={`tabular-nums ${ink}`}>{value}</dd>
    </div>
  );
}
