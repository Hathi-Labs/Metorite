/**
 * DataTable: sort, a text filter and paging on plain rows (STU-CF-R1). The rows come from the
 * screen, so the part reads no network. For rows of the door, read them first and pass them in.
 *
 *     <DataTable
 *       columns={[{ key: "name", header: "Name" }, { key: "amount", header: "Amount", align: "right" }]}
 *       data={rows}
 *     />
 */
import { useEffect, useRef, useState } from "react";
import type { CSSProperties, ReactElement, ReactNode } from "react";
import type * as React from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import type { Row } from "@/lib/studio/dataDoor";
import { mainFrame } from "@/lib/studio/frameFact";

import { cx } from "./cx";
import { kitItems, kitProps } from "./kitProps";
import type { ItemSpec, PartSpec } from "./kitProps";
import { cellKind, filterRows, nextSort, pageCount, pageSlice, sortRows } from "./dataTableModel";
import type { CellKind, SortState } from "./dataTableModel";
import { formatMoney, isMoney } from "./format";
import { OverflowTip } from "./overflowTip";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "./table";

export interface DataTableColumn {
  /** The field of the row. `accessorKey` is the same, as in TanStack Table. */
  key?: string;
  accessorKey?: string;
  /** The words of the header. The key when left out. `label` and `title` work too. */
  header?: string;
  label?: string;
  title?: string;
  /** The same as `key`. */
  field?: string;
  /**
   * Draw the cell yourself. The argument is `{ value, row }`: `value` is the field, `row` is the whole row.
   * It also holds each field of the row, so `(row) => row.name` works. `({ row }) => row.original.name` works too.
   */
  cell?: (cell: any) => ReactNode;
  /** The header sorts the rows. On by default. */
  sortable?: boolean;
  /** Numbers and money align right by themselves. Say `left` to turn that off. */
  align?: "left" | "right";
  /** The width of the column: a number in pixels, or a CSS length such as `12rem`. */
  width?: number | string;
  /** The least width of the column. Past the sum of these, the table scrolls inside its box. */
  minWidth?: number | string;
  /** One line with an ellipsis, and the whole text in a tooltip. The widest it grows is `width` (default 20rem). */
  truncate?: boolean;
  /** `end` keeps the column at the right edge of a wide table. A column named `actions`, or headed "Action(s)", is pinned by itself. */
  pin?: "end";
  /** No wrap. Ids, dates, numbers and money never wrap by themselves, so this is for the rest. */
  nowrap?: boolean;
}

export interface DataTableProps {
  columns: DataTableColumn[];
  data: Row[];
  /** Rows on a page. Default 10. */
  pageSize?: number;
  /**
   * The table's own filter box. OFF by default (task 5761). A screen has a FilterBar search in most views, and a
   * second "Filter rows" box beside it confuses the member. Set `filterable` for a table with no FilterBar.
   * A `searchPlaceholder` or `searchable` turns the box on too, so those props are never dead.
   */
  filterable?: boolean;
  /** The words in the empty filter box. */
  searchPlaceholder?: string;
  /** The words when no row is left. */
  emptyText?: string;
  onRowClick?: (row: Row) => void;
  className?: string;
  /** The same as `data`. */
  rows?: Row[];
  /** The same as `filterable`. */
  searchable?: boolean;
}

const DATA_TABLE: PartSpec = {
  known: ["columns", "data", "pageSize", "filterable", "searchPlaceholder", "emptyText", "onRowClick", "className"],
  aliases: { rows: "data", items: "data", records: "data", searchable: "filterable", onRowSelect: "onRowClick", onRowPress: "onRowClick" },
  hint: "Use columns (an array of {key, header, cell?}), data (an array of rows), pageSize, filterable, emptyText and onRowClick(row).",
};

const COLUMN: ItemSpec = {
  known: ["key", "accessorKey", "header", "label", "title", "field", "cell", "sortable", "align", "width", "minWidth", "truncate", "nowrap", "pin", "id"],
  aliases: { accessor: "key", dataKey: "key", Header: "header", Cell: "cell", render: "cell", enableSorting: "sortable", size: "width", minSize: "minWidth" },
  hint: "Use {key, header, cell?, align?, width?, minWidth?, truncate?}.",
};

/** The argument of `cell`: the row's fields, the kit's `{ value, row }`, and the TanStack `row.original` and `getValue()`. */
function cellArg(value: unknown, row: Row): Record<string, unknown> {
  return { ...row, value, row: { ...row, original: row }, getValue: () => value };
}

function keyOf(c: DataTableColumn): string {
  return c.key ?? c.accessorKey ?? c.field ?? "";
}

function shown(value: unknown): ReactNode {
  if (value === null || value === undefined || value === "") return "";
  if (isMoney(value)) return formatMoney(value);
  if (value instanceof Date) return value.toISOString().slice(0, 10);
  if (Array.isArray(value)) return value.map((v) => (typeof v === "object" && v !== null ? label(v) : String(v))).join(", ");
  if (typeof value === "object") return label(value);
  return String(value);
}

/** A readable text for an object that is no money: its name, label, title, email or id. JSON is the last choice. */
function label(value: object): string {
  const o = value as Record<string, unknown>;
  for (const k of ["name", "label", "title", "email", "id"]) if (typeof o[k] === "string" && o[k]) return o[k] as string;
  return JSON.stringify(value);
}

/**
 * The column that stays at the right edge. Only the LAST column, and only when it says it is the action column:
 * `pin: "end"`, a key `actions`, or a header "Action" or "Actions". A leading column with no header (an avatar, a
 * status dot) is never pinned.
 */
export function isActionColumn(c: DataTableColumn, index: number, count: number): boolean {
  if (index !== count - 1) return false;
  if (c.pin === "end") return true;
  const head = (c.header ?? c.label ?? c.title)?.trim();
  return /^actions?$/i.test(keyOf(c)) || /^actions?$/i.test(head ?? "");
}
// `group-hover` follows the tint of the row, so a hovered row has no pale patch at its pinned cell.
const STICKY_ACTION = "sticky right-0 z-20 bg-background group-hover/row:bg-secondary";

const px = (v: number | string | undefined): string | undefined => (typeof v === "number" ? `${v}px` : v);

/** True while the box has columns past its right edge. The edge fade and the cue read it. */
function useMoreRight(): [React.RefObject<HTMLDivElement | null>, boolean] {
  const box = useRef<HTMLDivElement | null>(null);
  const [more, setMore] = useState(false);
  useEffect(() => {
    const el = box.current?.querySelector<HTMLElement>(".overflow-x-auto");
    if (!el) return;
    const read = () => setMore(el.scrollLeft + el.clientWidth < el.scrollWidth - 1);
    read();
    el.addEventListener("scroll", read, { passive: true });
    const ro = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(read);
    ro?.observe(el);
    const table = el.querySelector("table");
    if (table) ro?.observe(table);
    return () => {
      el.removeEventListener("scroll", read);
      ro?.disconnect();
    };
  });
  return [box, more];
}

export function DataTable(raw: DataTableProps): ReactElement {
  const { columns: columnsIn, data: dataIn, pageSize = 10, filterable: filterableIn, searchPlaceholder: placeholderIn, emptyText = "No rows to show.", onRowClick, className } =
    kitProps("DataTable", raw, DATA_TABLE);
  // The box is opt-in (task 5761). A live screen of an org off the code-first fact keeps main's default, a box on.
  const filterable = filterableIn ?? (placeholderIn !== undefined || mainFrame());
  const searchPlaceholder = placeholderIn ?? "Filter rows";
  const columns = kitItems<DataTableColumn>("DataTable", columnsIn, COLUMN);
  const data = Array.isArray(dataIn) ? dataIn : [];
  const [sort, setSort] = useState<SortState | null>(null);
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);
  const [box, moreRight] = useMoreRight();

  const keys = columns.map(keyOf).filter(Boolean);
  const kinds = columns.map((c) => cellKind(data.map((r) => (keyOf(c) ? r[keyOf(c)] : undefined))));
  const widthOf = (c: DataTableColumn): CSSProperties => ({ width: px(c.width), minWidth: px(c.minWidth) });
  const rows = sortRows(filterRows(data, keys, query), sort);
  const pages = pageCount(rows.length, pageSize);
  const at = Math.min(page, pages - 1);
  const visible = pageSlice(rows, at, pageSize);
  const from = rows.length === 0 ? 0 : at * pageSize + 1;

  return (
    <div className={cx("flex w-full min-w-0 max-w-full flex-col gap-3", className)}>
      {filterable ? (
        <Input
          icon="Search"
          data-cc-search=""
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
      {/* The table scrolls inside this box, so a wide table never pushes the page or hides its last column. */}
      <div ref={box} data-table-box="" className="relative min-w-0 max-w-full overflow-hidden rounded-lg border border-border">
        {moreRight ? (
          <div aria-hidden data-table-more="" className="pointer-events-none absolute inset-y-0 right-0 z-10 flex w-10 items-center justify-end bg-gradient-to-l from-background to-transparent pr-1 text-muted-foreground">
            <Icon name="ChevronRight" size={14} />
          </div>
        ) : null}
        <Table>
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              {columns.map((c, ci) => {
                const key = keyOf(c);
                const right = (c.align ?? (kinds[ci] === "number" || kinds[ci] === "money" ? "right" : "left")) === "right";
                const canSort = c.sortable !== false && key !== "";
                const active = sort?.key === key ? sort.dir : null;
                const label = c.header ?? c.label ?? c.title ?? key;
                return (
                  <TableHead
                    key={key || label}
                    aria-sort={active === "asc" ? "ascending" : active === "desc" ? "descending" : undefined}
                    style={widthOf(c)}
                    className={cx(right && "text-right", isActionColumn(c, ci, columns.length) && STICKY_ACTION)}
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
                  // Task 6667: the end-of-build check opens one row that opens a record (viewWalk.ts).
                  data-cc-open={onRowClick ? "row" : undefined}
                  className={cx("group/row", onRowClick && "cursor-pointer")}
                >
                  {columns.map((c, ci) => {
                    const key = keyOf(c);
                    const value = key ? row[key] : undefined;
                    const kind: CellKind = kinds[ci];
                    const right = (c.align ?? (kind === "number" || kind === "money" ? "right" : "left")) === "right";
                    const one = c.nowrap === true || (c.truncate !== true && (kind === "number" || kind === "money" || kind === "id" || kind === "date"));
                    const content = c.cell ? c.cell(cellArg(value, row)) : shown(value);
                    return (
                      <TableCell
                        key={key || c.header || c.label}
                        style={c.truncate ? { ...widthOf(c), maxWidth: px(c.width) ?? "20rem" } : widthOf(c)}
                        className={cx(right && "text-right tabular-nums", one && "whitespace-nowrap", isActionColumn(c, ci, columns.length) && STICKY_ACTION)}
                      >
                        {c.truncate ? <OverflowTip>{content}</OverflowTip> : content}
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
