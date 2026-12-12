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
 * by that column, and a second click turns the order round.
 *
 * ## Rules of this surface
 *
 * 1. **Counts only.** The read holds no message, no title and no tool text.
 * 2. **No mark on a person.** No colour, badge or rank marks a person as low
 *    or high (§12.5 rule 4). The table opens sorted by name. The status word
 *    of an invited or a suspended member is the Seats tab's word.
 * 3. **"Not available" is not a zero.** When the Console gives no answer, the
 *    AI column reads "Not available", and the counts of the gateway still show.
 *
 * The rules live in `lib/usageTable.ts`, where a test reaches them.
 */

import { useMemo, useState } from "react";

import Button from "@/components/ui/Button";
import Icon from "@/components/Icon";
import FilterPills from "@/components/FilterPills";
import { Skeleton } from "@/components/ui/Skeleton";

import {
  DEFAULT_SORT,
  USAGE_COLUMNS,
  appNames,
  companyLine,
  creditCell,
  displayName,
  lastActiveCell,
  nextSort,
  notActive,
  restLine,
  sortUsageRows,
  windowLabel,
  type UsageReport,
  type UsageRow,
  type UsageSortKey,
} from "./lib/usageTable";

interface UsageTabProps {
  report: UsageReport | null;
  loading: boolean;
  error: string;
  onRefresh: () => void;
}

export default function UsageTab({ report, loading, error, onRefresh }: UsageTabProps) {
  const [sort, setSort] = useState(DEFAULT_SORT);
  const [filter, setFilter] = useState("all");

  const rows = useMemo(() => {
    if (!report) return [];
    const base = filter === "inactive" ? notActive(report.rows) : report.rows;
    return sortUsageRows(base, sort.key, sort.direction);
  }, [report, filter, sort]);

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

  const line = companyLine(report);
  const rest = restLine(report);
  const idle = notActive(report.rows).length;
  const nobody = report.company.active === 0;

  return (
    <div className="flex flex-col gap-4">
      <div className="rounded-xl border border-border bg-card/40 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-foreground">Usage this week</h2>
          <div className="flex items-center gap-2">
            <span className="text-[11px] text-muted-foreground">{windowLabel(report)}</span>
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
          {line.active} · {line.questions} · {line.credits}
        </p>
      </div>

      {error && (
        <div className="flex items-start gap-2 rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive">
          <Icon name="AlertTriangle" size={13} className="mt-0.5 shrink-0" />
          <span className="flex-1">{error}</span>
        </div>
      )}

      {nobody && (
        <p className="text-xs text-muted-foreground">
          No member asked a question or made a task in these 7 days. Each member
          still has a row, so you can see who has not started.
        </p>
      )}

      <FilterPills
        className="border-b-0 px-0 sm:px-0"
        items={[
          { id: "all", label: "All members", count: report.rows.length },
          { id: "inactive", label: "Not active this week", count: idle },
        ]}
        activeId={filter}
        onChange={setFilter}
      />

      {rows.length === 0 ? (
        <p className="text-xs text-muted-foreground">
          Each member was active on one or more days this week.
        </p>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-border">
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
                    onSort={() => setSort(nextSort(sort, column.key))}
                    column={column.key}
                  />
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <UsageRowView key={row.email} row={row} />
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="flex flex-col gap-1 text-[11px] text-muted-foreground">
        {rest !== null && <p>{rest}.</p>}
        <p>
          A question is a message that a member wrote in a chat, also on
          WhatsApp. A tap on a button is not a question. Days active counts the
          days with a question or a task made by hand.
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

function UsageRowView({ row }: { row: UsageRow }) {
  const status = row.status === "active" ? "" : row.status;
  return (
    <tr className="border-b border-border last:border-b-0">
      <td className="max-w-[150px] px-3 py-2 sm:max-w-[280px]">
        <div className="truncate text-sm font-medium text-foreground" title={displayName(row)}>
          {displayName(row)}
        </div>
        <div className="truncate text-[11px] text-muted-foreground" title={row.email}>
          {row.email}
          {status && ` · ${status}`}
        </div>
      </td>
      <td className="px-3 py-2 text-right tabular-nums text-foreground">{row.days_active}</td>
      <td className="px-3 py-2 text-right tabular-nums text-foreground">{row.questions}</td>
      <td
        className={`px-3 py-2 text-right tabular-nums ${
          row.credits === null ? "text-muted-foreground" : "text-foreground"
        }`}
      >
        {creditCell(row.credits)}
      </td>
      <td
        className="px-3 py-2 text-right tabular-nums text-foreground"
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
