import { describe, expect, it } from "vitest";

import { columnLetters, cutNote, isNumeric, refusalSentence, tableUrl, type SheetData } from "./sheetTable";

const sheet = (over: Partial<SheetData>): SheetData => ({
  name: "S", hidden: false, rows: [["a", "b"]], total_rows: 1, total_cols: 2, cut: false, ...over,
});

describe("sheetTable (FV-1)", () => {
  it("adds format=table to a file route", () => {
    expect(tableUrl("/api/x/file?path=a.xlsx")).toBe("/api/x/file?path=a.xlsx&format=table");
    expect(tableUrl("/api/email/attachments/1/download")).toBe("/api/email/attachments/1/download?format=table");
  });

  it("names columns A, Z, AA, CV", () => {
    expect([0, 25, 26, 99].map(columnLetters)).toEqual(["A", "Z", "AA", "CV"]);
  });

  it("aligns numbers right and text left", () => {
    for (const v of ["4", "12.5", "-3", "1e5", " 7 ", ".5"]) expect(isNumeric(v), v).toBe(true);
    for (const v of ["", "abc", "1,000", "46301a", "2026-12-09"]) expect(isNumeric(v), v).toBe(false);
  });

  it("says nothing when no rows were cut", () => {
    expect(cutNote(sheet({}), 1)).toBeNull();
  });

  it("says how many rows it shows when rows were cut", () => {
    const rows = Array.from({ length: 1000 }, () => ["x"]);
    expect(cutNote(sheet({ rows, total_rows: 12345, total_cols: 1, cut: true }), 1000)).toBe(
      "Showing the first 1,000 rows of 12,345. Download the file to see all of it.",
    );
  });

  it("says how many columns it shows when columns were cut", () => {
    const rows = [Array.from({ length: 100 }, () => "x")];
    expect(cutNote(sheet({ rows, total_rows: 1, total_cols: 150, cut: true }), 1)).toBe(
      "Showing the first 100 columns of 150. Download the file to see all of it.",
    );
  });

  it("reads the sentence out of the proxy wrapper and out of a bare detail", () => {
    const sentence = "I could not read this file as an Excel workbook.";
    expect(refusalSentence(JSON.stringify({ error: JSON.stringify({ detail: sentence }) }))).toBe(sentence);
    expect(refusalSentence(JSON.stringify({ detail: sentence }))).toBe(sentence);
    expect(refusalSentence("<html>")).toBe("This file could not be read.");
  });
});
