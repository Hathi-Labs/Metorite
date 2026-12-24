"use client";

/**
 * SheetView — a workbook, a CSV or a TSV as a grid (FV-1, task 5763).
 *
 * The server parses and cuts the file (`lib/sheetTable.ts` holds the answer).
 * This draws it: one tab for each sheet, column letters and row numbers with
 * sticky headers, numbers to the right, and a note when the preview cut rows.
 * Design-system tokens only. No spreadsheet library runs in the browser.
 */

import { useState } from "react";

import { columnLetters, cutNote, isNumeric, type SheetsAnswer } from "@/lib/sheetTable";

export default function SheetView({ data }: { data: SheetsAnswer }) {
  const [active, setActive] = useState(0);
  const sheet = data.sheets[Math.min(active, data.sheets.length - 1)];
  if (!sheet) {
    return <p className="text-sm text-muted-foreground">This file holds no sheets.</p>;
  }
  const cols = sheet.rows[0]?.length ?? 0;
  const note = cutNote(sheet, sheet.rows.length);

  return (
    <div className="flex min-h-0 flex-col gap-2">
      {data.sheets.length > 1 && (
        <div role="tablist" aria-label="Sheets" className="flex gap-1 overflow-x-auto border-b border-border">
          {data.sheets.map((s, i) => (
            <button
              key={`${i}-${s.name}`}
              role="tab"
              type="button"
              aria-selected={i === active}
              onClick={() => setActive(i)}
              className={`-mb-px shrink-0 border-b-2 px-2.5 py-2 text-sm tech-transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                i === active
                  ? "border-primary font-medium text-foreground"
                  : "border-transparent text-muted-foreground hover:text-foreground"
              }`}
            >
              {s.name || `Sheet ${i + 1}`}
              {s.hidden ? " (hidden)" : ""}
            </button>
          ))}
        </div>
      )}

      {sheet.rows.length === 0 ? (
        <p className="py-6 text-sm text-muted-foreground">This sheet is empty.</p>
      ) : (
        <div className="max-h-[65vh] w-fit max-w-full overflow-auto rounded border border-border">
          <table className="border-collapse text-sm tabular-nums">
            <thead>
              <tr>
                <th className="sticky left-0 top-0 z-20 border-b border-r border-border bg-card px-2 py-1" />
                {Array.from({ length: cols }, (_, c) => (
                  <th
                    key={c}
                    scope="col"
                    className="sticky top-0 z-10 min-w-16 border-b border-r border-border bg-card px-2 py-1 text-center text-xs font-medium text-muted-foreground"
                  >
                    {columnLetters(c)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {sheet.rows.map((row, r) => (
                <tr key={r}>
                  <th
                    scope="row"
                    className="sticky left-0 z-10 border-b border-r border-border bg-card px-2 py-1 text-right text-xs font-medium text-muted-foreground"
                  >
                    {r + 1}
                  </th>
                  {row.map((value, c) => (
                    <td
                      key={c}
                      className={`max-w-[24rem] truncate border-b border-r border-border px-2 py-1 text-foreground ${
                        isNumeric(value) ? "text-right" : "text-left"
                      }`}
                      title={value.length > 40 ? value : undefined}
                    >
                      {value}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {note && <p className="text-xs text-muted-foreground">{note}</p>}
      {data.stopped && (
        <p className="text-xs text-muted-foreground">
          This file is larger than the reader takes, so the grid may miss sheets, rows or columns.
        </p>
      )}
    </div>
  );
}
