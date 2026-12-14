/**
 * CRX 6a (task 2735, crm_complete.md §12): the screen of the import. The flag
 * off draws nothing. A plan shows the columns, the counts, the duplicates and
 * the problems before the start. Nothing here writes: the server does.
 */

import { readFileSync } from "node:fs";
import { join } from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import * as im from "../lib/importData";
import type { ImportPlan, ImportRun } from "../lib/importData";
import { visibleSections } from "../lib/settingsSections";
import { ImportView, type ImportHandlers } from "./ImportCard";

const read = (path: string) => readFileSync(join(__dirname, path), "utf-8");

const plan: ImportPlan = {
  fields: [
    { key: "email", label: "Email" },
    { key: "phone", label: "Phone" },
  ],
  columns: [
    { heading: "E-mail", field: "email", samples: ["a@x.test"] },
    { heading: "Colour", field: null, samples: [] },
  ],
  questions: [],
  shown: ["Email"],
  preview: [
    { n: 1, outcome: "new", name: "Asha", cells: ["a@x.test"] },
    { n: 2, outcome: "bad", name: "", cells: ["nope"] },
  ],
  currencies: [],
  counts: { new: 12, match: 3, bad: 1, noted: 0, companies: 0 },
  matches: [{ n: 5, outcome: "match", name: "Ben", why: "Same email as the lead Ben", cells: [] }],
  problems: [{ n: 2, outcome: "bad", name: "", why: "Email: “nope” is not an email address.", cells: [] }],
  before: null,
  blocked: null,
};
const draft: ImportRun = {
  id: "1", entity: "leads", file_name: "leads.csv", state: "draft", paused: false, sheets: [],
  on_match: "skip", total: 16, done: 0, counts: {}, created_by: "a@x.test",
  created_at: "2026-12-11T00:00:00Z", plan,
};
const none = vi.fn();
const handlers: ImportHandlers = {
  onEntity: none, onFile: none, onTag: none, onSheet: none, onPatch: none, onStart: none, onStop: none,
  onUndo: none, onRemove: none, onDownload: none, onOpen: none,
};
const html = (run: ImportRun | null, more: Partial<Parameters<typeof ImportView>[0]> = {}) =>
  renderToStaticMarkup(
    createElement(ImportView, { runs: [], run, entity: "leads", handlers, ...more }),
  );
const ids = (ctx: Parameters<typeof visibleSections>[0]) => visibleSections(ctx).map((s) => s.id);

describe("a draft with a tag, after the tags go off", () => {
  it("says that it adds no tag, and it still starts", () => {
    const tagged = { ...draft, tag_id: "t1" };
    const off = html(tagged, { tagsOff: true });
    expect(off).toContain(im.NO_TAGS);
    expect(off).not.toContain("deleted");
    expect(html(tagged)).not.toContain(im.NO_TAGS);
    expect(html({ ...draft, tag_id: null }, { tagsOff: true })).not.toContain(im.NO_TAGS);
  });
});

describe("the section", () => {
  it("shows to an admin of a Native CRM with the flag, and to nobody else", () => {
    const on = { isAdmin: true, mode: "native" as const, imports: true };
    expect(ids(on)).toContain("import");
    expect(ids({ ...on, imports: false })).not.toContain("import");
    expect(ids({ isAdmin: true, mode: "native" })).not.toContain("import");
    expect(ids({ ...on, isAdmin: false })).not.toContain("import");
    expect(ids({ ...on, mode: "mirror" })).not.toContain("import");
  });

  it("gives the lists no button while the flag is off", () => {
    const page = read("../page.tsx");
    expect(page).toContain('useImportFlag(ctx.mode === "native") && ctx.isAdmin');
    expect(page).toMatch(/onImport=\{\s*importFlag && isImportEntity\(filterEntity\)/);
    expect(read("./CrmViewBar.tsx")).toContain("{onImport ? (");
  });
});

describe("the card", () => {
  it("starts with the kind of record and a file", () => {
    const out = html(null);
    expect(out).toContain("Choose a file");
    expect(out).toContain(im.FILE_LIMITS);
    expect(out).toMatch(/<input[^>]*type="file"[^>]*class="hidden"/);
  });

  it("shows the plan before the write", () => {
    const out = html(draft);
    for (const word of ["E-mail", "Leave out", "Import 12 leads", "Same email as the lead Ben",
      "is not an email address", "Download the rows to check", "16 rows · Leads", im.QUIET_NOTE]) {
      expect(out).toContain(word);
    }
    expect(out).toContain(">12<");
  });

  it("holds the start while a question is open", () => {
    const blocked = { ...draft, plan: { ...plan, blocked: "Answer the question about your file first.",
      questions: [{ kind: "dates" as const, examples: ["03/04/2026"], answer: null, by: null }] } };
    const out = html(blocked);
    expect(out).toContain("Day first");
    expect(out).toMatch(/<button[^>]*disabled=""[^>]*>(?:(?!<\/button>).)*Import<\/span>|<button[^>]*disabled=""[^>]*>Import</);
    // The rows are no problem yet: they wait for the answer.
    expect(out).not.toContain("is not an email address");
  });

  it("goes on after a lost page", () => {
    const running = { ...draft, state: "running" as const, plan: null, done: 8 };
    expect(html(running)).toContain("8 of 16 rows");
    expect(html(running)).not.toContain("Continue");
    expect(html({ ...running, paused: true })).toContain("Continue");
    const done = { ...running, state: "done" as const };
    expect(im.unfinished([done, draft, running])).toBe(running);
    expect(im.unfinished([done, draft])).toBe(draft);
    expect(im.unfinished([done])).toBeNull();
  });

  it("offers Undo for an import that made something", () => {
    const done: ImportRun = { ...draft, state: "done", plan: null, change_id: "c", can_undo: true, has_rows: true,
      counts: { made: 12, changed: 0, skipped: 3, bad: 1, noted: 0 } };
    expect(html(done)).toMatch(/>Undo</);
    expect(html(done)).toContain("12 leads added, 3 duplicates skipped, 1 row with a problem.");
    expect(html({ ...done, counts: { made: 0, bad: 1 } })).not.toMatch(/>Undo</);
    // The rows that an Undo needs go after 30 days.
    expect(html({ ...done, can_undo: false })).not.toMatch(/>Undo</);
    expect(html(done)).toContain('href="/crm?tab=leads"');
    expect(html(done)).toContain("Download the rows left out");
    // The rows went, so the report would be empty.
    expect(html({ ...done, has_rows: false })).not.toContain("Download the rows");
    expect(html({ ...done, state: "undone" })).not.toMatch(/>Undo</);
    expect(html(null, { runs: [done] })).toContain("Earlier imports");
  });

  it("shows the newest earlier imports, and the other ones on a click", () => {
    const runs = Array.from({ length: 8 }, (_, i): ImportRun => ({
      ...draft, id: `r${i}`, file_name: `f${i}.csv`, state: "undone", plan: null }));
    expect(html(null, { runs })).toContain("f4.csv");
    expect(html(null, { runs })).not.toContain("f5.csv");
    expect(html(null, { runs })).toContain("Show all 8");
  });

  it("goes to the top when the step changes", () => {
    expect(read("./ImportCard.tsx")).toMatch(/scrollTo\?\.\(\{ top: 0 \}\);\s*\}, \[run\?\.id, run\?\.state\]\)/);
  });

  it("leaves room for the Ask bar, and puts the header button under a phone's note", () => {
    expect(read("./ImportCard.tsx")).toContain('className="pb-askbar flex-1');
    expect(html({ ...draft, state: "done", plan: null })).toContain("flex-col items-start sm:flex-row");
  });

  it("keeps the 12 px floor and the shared kit", () => {
    const source = read("./ImportCard.tsx");
    expect(source).not.toMatch(/text-\[(9|10|11)px\]/);
    expect(source).not.toMatch(/<(button|select|textarea)[\s>]/);
  });
});

describe("the words", () => {
  it("names one and many", () => {
    expect(im.countText(1, "contacts")).toBe("1 person");
    expect(im.countText(1200, "organizations")).toBe("1,200 companies");
  });

  it("says what the start button does", () => {
    expect(im.startLabel(draft)).toBe("Import 12 leads");
    const update = { ...draft, on_match: "update" as const };
    expect(im.startLabel(update)).toBe("Import 12 leads, update up to 3");
    expect(im.startLabel({ ...update, plan: { ...plan, counts: { new: 0, match: 1 } } }))
      .toBe("Update up to 1 lead");
  });

  it("says what it reads and how", () => {
    expect(im.fileText({ ...draft, encoding: "utf-8" })).toBe("16 rows · Leads");
    expect(im.fileText({ ...draft, encoding: "cp1252" })).toContain("Windows text");
    expect(im.currencyText(["$", "₹"])).toContain("$ and ₹");
    expect(html({ ...draft, plan: { ...plan, currencies: ["$"] } })).toContain("amounts in $.");
    expect(html(null)).toContain("The file holds:");
    expect(im.IMPORT_NOTE).not.toMatch(/every change/);
    expect(im.whenText(draft)).toContain("2026");
  });

  it("gives a field to one column", () => {
    expect(im.mapWith(plan, 1, "email")).toEqual([null, "email"]);
    expect(im.mapWith(plan, 0, "")).toEqual([null, null]);
    expect(im.mapWith(plan, 1, "phone")).toEqual(["email", "phone"]);
  });

  it("sends the answer of a question", () => {
    const q = { examples: [], answer: null, by: null };
    expect(im.answerPatch({ ...q, kind: "dates" }, "dmy")).toEqual({ date_order: "dmy" });
    expect(im.answerPatch({ ...q, kind: "numbers" }, "comma")).toEqual({ number_style: "comma" });
  });
});

describe("the calls", () => {
  it("sends the bytes of the file, and the proxy passes them on", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify(draft)));
    vi.stubGlobal("fetch", fetch);
    const file = new File([new Uint8Array([0xef, 0xbb, 0xbf, 65])], "a.csv");
    await im.uploadImport("leads", file, "Two");
    const [url, init] = fetch.mock.calls[0];
    expect(url).toBe("/api/crm/imports?entity=leads&name=a.csv&sheet=Two");
    expect(init.body).toBe(file);
    expect(init.headers["Content-Type"]).toBe("application/octet-stream");
    vi.unstubAllGlobals();
    const proxy = read("../../api/crm/[...path]/route.ts");
    expect(proxy).toContain('const FILE_PATHS = new Set(["imports", "prices/import"])');
    expect(proxy).toMatch(/if \(file\) \{\s*init\.body = await req\.arrayBuffer\(\)/);
  });
});
