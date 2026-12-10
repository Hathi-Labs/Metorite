/**
 * The rules of `DataTable` (STU-CF-R1): sort, a text filter and paging on plain rows.
 * Pure functions, so a test reads them with no DOM. Nothing here reads the network.
 */
import type { Row } from "@/lib/studio/dataDoor";

export type SortDir = "asc" | "desc";
export interface SortState {
  key: string;
  dir: SortDir;
}

/** The click on a header: ascending, then descending, then the order of the data. */
export function nextSort(current: SortState | null, key: string): SortState | null {
  if (!current || current.key !== key) return { key, dir: "asc" };
  return current.dir === "asc" ? { key, dir: "desc" } : null;
}

const isBlank = (v: unknown) => v === null || v === undefined || v === "";

/** Numbers by value, dates by time, text by `localeCompare` with digits in order. A blank value sorts last. */
export function compareValues(a: unknown, b: unknown): number {
  if (isBlank(a) || isBlank(b)) return isBlank(a) ? (isBlank(b) ? 0 : 1) : -1;
  if (typeof a === "number" && typeof b === "number") return a - b;
  if (a instanceof Date && b instanceof Date) return a.getTime() - b.getTime();
  if (typeof a === "boolean" && typeof b === "boolean") return Number(a) - Number(b);
  return String(a).localeCompare(String(b), undefined, { numeric: true, sensitivity: "base" });
}

/** A copy of `rows` in the order of `sort`. The sort is stable, and a blank value stays last either way. */
export function sortRows(rows: readonly Row[], sort: SortState | null): Row[] {
  const out = [...rows];
  if (!sort) return out;
  const sign = sort.dir === "asc" ? 1 : -1;
  return out
    .map((row, index) => ({ row, index }))
    .sort((x, y) => {
      const a = x.row[sort.key];
      const b = y.row[sort.key];
      const blank = Number(isBlank(a)) - Number(isBlank(b));
      if (blank !== 0) return blank;
      return sign * compareValues(a, b) || x.index - y.index;
    })
    .map((x) => x.row);
}

/** The rows with every word of `query` in one of `keys`. No case. An empty query keeps every row. */
export function filterRows(rows: readonly Row[], keys: readonly string[], query: string): Row[] {
  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (words.length === 0) return [...rows];
  return rows.filter((row) => {
    const hay = keys.map((k) => String(row[k] ?? "").toLowerCase()).join("\u0000");
    return words.every((w) => hay.includes(w));
  });
}

/** How many pages `total` rows take. Never fewer than one. */
export function pageCount(total: number, size: number): number {
  return Math.max(1, Math.ceil(total / Math.max(1, size)));
}

/** The rows of page `page` (from 0). A page past the end reads as the last page. */
export function pageSlice(rows: readonly Row[], page: number, size: number): Row[] {
  const last = pageCount(rows.length, size) - 1;
  const at = Math.min(Math.max(0, page), last);
  return rows.slice(at * size, at * size + size);
}

export type CellKind = "text" | "number" | "money" | "date" | "id";

const DATE_TEXT = /^\d{4}-\d{2}-\d{2}(?:[T ][\d:.]+(?:Z|[+-]\d{2}:?\d{2})?)?$/;

/**
 * What a column holds, from its first value that is not blank. A number or a money value aligns right
 * and never wraps. A date and a short text with no space (an id, a code, an email) never wrap either.
 */
export function cellKind(values: readonly unknown[]): CellKind {
  const v = values.find((x) => x !== null && x !== undefined && x !== "");
  if (typeof v === "number") return "number";
  if (v && typeof v === "object" && !Array.isArray(v) && typeof (v as { minor?: unknown }).minor === "number" && typeof (v as { currency?: unknown }).currency === "string") return "money";
  if (v instanceof Date) return "date";
  if (typeof v === "string") {
    if (DATE_TEXT.test(v)) return "date";
    if (v.length <= 40 && !/\s/.test(v)) return "id";
  }
  return "text";
}
