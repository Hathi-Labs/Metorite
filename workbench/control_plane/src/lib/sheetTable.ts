/**
 * The grid of a workbook, a CSV or a TSV, as the gateway sends it (FV-1,
 * task 5763). The server parses (`attachment_text.extract_table`) and cuts
 * the rows to 1,000 and the columns to 100. This file holds the answer's
 * shape and the small rules the viewer needs: the address of the preview, the
 * column letters, and the words of a cut or a refusal.
 */

export interface SheetData {
  name: string;
  hidden: boolean;
  /** Cell text, row by row, as the file stores it. An empty cell is "". */
  rows: string[][];
  total_rows: number;
  total_cols: number;
  /** True when rows or columns past the preview are left out. */
  cut: boolean;
}

export interface SheetsAnswer {
  sheets: SheetData[];
  /** A reader cap ended the read early, so the grid may miss more. */
  stopped: boolean;
}

/** The address of a server preview: the file's own route, with `format=`
 *  (`table` for a sheet, FV-1, and `slides` for a deck, FV-2). */
export function previewUrl(fileUrl: string, format: "table" | "slides" | "text"): string {
  return `${fileUrl}${fileUrl.includes("?") ? "&" : "?"}format=${format}`;
}

/** The address of the grid: the file's own route, with `format=table`. */
export function tableUrl(fileUrl: string): string {
  return previewUrl(fileUrl, "table");
}

/** `0` is `A`, `26` is `AA`. */
export function columnLetters(index: number): string {
  let n = index + 1;
  let out = "";
  while (n > 0) {
    const rem = (n - 1) % 26;
    out = String.fromCharCode(65 + rem) + out;
    n = Math.floor((n - 1) / 26);
  }
  return out;
}

const NUMBER = /^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$/;

/** A value that a member reads as a number: it aligns to the right. */
export function isNumeric(value: string): boolean {
  return NUMBER.test(value.trim());
}

/** The note under a sheet that the preview cut, or `null`. */
export function cutNote(sheet: SheetData, shownRows: number): string | null {
  if (!sheet.cut) return null;
  const rowsCut = sheet.total_rows > shownRows;
  const colsCut = sheet.rows.length > 0 && sheet.total_cols > sheet.rows[0].length;
  const what = [
    rowsCut ? `the first ${shownRows.toLocaleString("en-US")} rows of ${sheet.total_rows.toLocaleString("en-US")}` : "",
    colsCut ? `the first ${sheet.rows[0].length.toLocaleString("en-US")} columns of ${sheet.total_cols.toLocaleString("en-US")}` : "",
  ].filter(Boolean).join(" and ");
  return `Showing ${what}. Download the file to see all of it.`;
}

/** The sentence of a refused read, from the proxy's answer. The proxy wraps
 *  the gateway's `{detail}` in `{error}`, as text. */
export function refusalSentence(body: string): string {
  const fallback = "This file could not be read.";
  try {
    const outer = JSON.parse(body) as { error?: unknown; detail?: unknown };
    let detail: unknown = outer.detail;
    if (detail === undefined && typeof outer.error === "string") {
      try {
        detail = (JSON.parse(outer.error) as { detail?: unknown }).detail ?? outer.error;
      } catch {
        detail = outer.error;
      }
    }
    return typeof detail === "string" && detail.trim() ? detail : fallback;
  } catch {
    return fallback;
  }
}
