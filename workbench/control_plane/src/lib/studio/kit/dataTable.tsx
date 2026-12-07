/**
 * DataTable: sort, a text filter and paging on plain rows (STU-CF-R1). The rows come from the
 * screen, so the part reads no network. For rows of the door, read them first and pass them in.
 *
 *     <DataTable
 *       columns={[{ key: "name", header: "Name" }, { key: "amount", header: "Amount", align: "right" }]}
 *       data={rows}
 *     />
 */
import { useState } from "react";
import type { ReactElement, ReactNode } from "react";

import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import type { Row } from "@/lib/studio/dataDoor";

import { cx } from "./cx";
import { filterRows, nextSort, pageCount, pageSlice, sortRows } from "./dataTableModel";
import type { SortState } from "./dataTableModel";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "./table";

export interface DataTableColumn {
  /** The field of the row. `accessorKey` is the same, as in TanStack Table. */
  key?: string;
  accessorKey?: string;
  /** The words of the header. The key when left out. */
  header?: string;
  /** Draw the cell yourself. `value` is the field, `row` is the whole row. */
  cell?: (cell: { value: unknown; row: Row }) => ReactNode;
  /** The header sorts the rows. On by default. */
  sortable?: boolean;
  align?: "left" | "right";
}

export interface DataTableProps {
  columns: DataTableColumn[];
  data: Row[];
  /** Rows on a page. Default 10. */
  pageSize?: number;
  /** The filter box. On by default. */
  filterable?: boolean;
  /** The words in the empty filter box. */
  searchPlaceholder?: string;
  /** The words when no row is left. */
  emptyText?: string;
  onRowClick?: (row: Row) => void;
  className?: string;
}

function keyOf(c: DataTableColumn): string {
  return c.key ?? c.accessorKey ?? "";
}

function shown(value: unknown): ReactNode {
  if (value === null || value === undefined || value === "") return "";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

export function DataTable({
  columns,
  data,
  pageSize = 10,
  filterable = true,
  searchPlaceholder = "Filter rows",
  emptyText = "No rows to show.",
  onRowClick,
  className,
}: DataTableProps): ReactElement {
  const [sort, setSort] = useState<SortState | null>(null);
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);

  const keys = columns.map(keyOf).filter(Boolean);
  const rows = sortRows(filterRows(data, keys, query), sort);
  const pages = pageCount(rows.length, pageSize);
  const at = Math.min(page, pages - 1);
  const visible = pageSlice(rows, at, pageSize);
  const from = rows.length === 0 ? 0 : at * pageSize + 1;

  return (
    <div className={cx("flex flex-col gap-3", className)}>
      {filterable ? (
        <Input
          icon="Search"
          inputSize="sm"
          aria-label="Filter rows"
          placeholder={searchPlaceholder}
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setPage(0);
          }}
          className="w-full sm:w-64"
        />
      ) : null}
      <div className="rounded-lg border border-border">
        <Table>
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              {columns.map((c) => {
                const key = keyOf(c);
                const canSort = c.sortable !== false && key !== "";
                const active = sort?.key === key ? sort.dir : null;
                const label = c.header ?? key;
                return (
                  <TableHead
                    key={key || label}
                    aria-sort={active === "asc" ? "ascending" : active === "desc" ? "descending" : undefined}
                    className={c.align === "right" ? "text-right" : undefined}
                  >
                    {canSort ? (
                      <Button
                        variant="ghost"
                        size="sm"
                        icon={active === "asc" ? "ArrowUp" : active === "desc" ? "ArrowDown" : "ChevronsUpDown"}
                        onClick={() => {
                          setSort(nextSort(sort, key));
                          setPage(0);
                        }}
                      >
                        {label}
                      </Button>
                    ) : (
                      label
                    )}
                  </TableHead>
                );
              })}
            </TableRow>
          </TableHeader>
          <TableBody>
            {visible.length === 0 ? (
              <TableRow className="hover:bg-transparent">
                <TableCell colSpan={Math.max(1, columns.length)} className="h-20 text-center text-muted-foreground">
                  {emptyText}
                </TableCell>
              </TableRow>
            ) : (
              visible.map((row, i) => (
                <TableRow
                  key={i}
                  onClick={onRowClick ? () => onRowClick(row) : undefined}
                  className={onRowClick ? "cursor-pointer" : undefined}
                >
                  {columns.map((c) => {
                    const key = keyOf(c);
                    const value = key ? row[key] : undefined;
                    return (
                      <TableCell key={key || c.header} className={c.align === "right" ? "text-right tabular-nums" : undefined}>
                        {c.cell ? c.cell({ value, row }) : shown(value)}
                      </TableCell>
                    );
                  })}
                </TableRow>
              ))
            )}
          </TableBody>
        </Table>
      </div>
      <div className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
        <span>
          {rows.length === 0 ? "0 rows" : `${from} to ${Math.min(rows.length, at * pageSize + pageSize)} of ${rows.length}`}
        </span>
        <div className="flex items-center gap-1">
          <Button
            variant="ghost"
            size="icon-sm"
            icon="ChevronLeft"
            aria-label="Previous page"
            disabled={at <= 0}
            onClick={() => setPage(at - 1)}
          />
          <span className="tabular-nums">
            Page {at + 1} of {pages}
          </span>
          <Button
            variant="ghost"
            size="icon-sm"
            icon="ChevronRight"
            aria-label="Next page"
            disabled={at >= pages - 1}
            onClick={() => setPage(at + 1)}
          />
        </div>
      </div>
    </div>
  );
}
