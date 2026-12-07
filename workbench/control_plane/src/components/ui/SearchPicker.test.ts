/**
 * REL-R3 fence: the ONE search picker of a record (`SearchPicker.tsx`).
 *
 * The runner has no DOM. The key rule, the wait and the list are pure, so this file drives them
 * directly. The box draws to a string for its aria. The Escape listener is a scan of the source,
 * as `crmU16.test.ts` scans it.
 *
 * Mutations (each was run, and each turned this file red):
 * M2. `waitedSearch` keeps a stale answer: "drops an answer older than the last query".
 * M3. The search runs with no wait: "asks once, for the last query".
 * M4. The arrows stop at the ends: "wraps at both ends".
 * M7. The box drops `aria-invalid`: "carries the form's error".
 */
import { readFileSync } from "node:fs";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import SearchPicker, {
  CLEAR_ROW, NO_MATCH_TEXT, SEARCH_WAIT_MS, type SearchAnswer, type SearchHit, pickerKey, pickerList, searchRows,
  waitedSearch,
} from "./SearchPicker";

const HITS: SearchHit[] = [{ id: "a", name: "Acme" }, { id: "b", name: "Bosch" }, { id: "c", name: "Cipla" }];

describe("the keys of the box", () => {
  const at = (active: number, over: Partial<{ open: boolean; listOpen: boolean; count: number }> = {}) =>
    ({ open: true, listOpen: true, active, count: 3, ...over });

  it("moves down and up, and wraps at both ends", () => {
    expect(pickerKey("ArrowDown", at(-1))).toEqual({ kind: "move", active: 0 });
    expect(pickerKey("ArrowUp", at(-1))).toEqual({ kind: "move", active: 2 });
    expect(pickerKey("ArrowDown", at(0))).toEqual({ kind: "move", active: 1 });
    expect(pickerKey("ArrowDown", at(2))).toEqual({ kind: "move", active: 0 });
    expect(pickerKey("ArrowUp", at(0))).toEqual({ kind: "move", active: 2 });
  });

  it("opens a closed list with an arrow, and does nothing with no row", () => {
    expect(pickerKey("ArrowDown", at(-1, { open: false, listOpen: false }))).toEqual({ kind: "open" });
    expect(pickerKey("ArrowDown", at(-1, { count: 0 }))).toEqual({ kind: "none" });
  });

  it("picks the marked row with Enter, and only in an open list", () => {
    expect(pickerKey("Enter", at(1))).toEqual({ kind: "pick", index: 1 });
    expect(pickerKey("Enter", at(-1))).toEqual({ kind: "none" });
    expect(pickerKey("Enter", at(1, { listOpen: false }))).toEqual({ kind: "none" });
    expect(pickerKey("a", at(1))).toEqual({ kind: "none" });
  });

  it("closes with Escape on the window, in the capture phase, so the dialog keeps its own Escape", () => {
    const src = readFileSync(new URL("./SearchPicker.tsx", import.meta.url), "utf-8");
    expect(src).toContain('window.addEventListener("keydown", onKey, true)');
    expect(src).toMatch(/if \(e\.key !== "Escape"\) return;\s+e\.preventDefault\(\);\s+e\.stopPropagation\(\);\s+setOpen\(false\);/);
    // The box keeps the focus: Escape closes the list and moves no focus.
    expect(src).not.toMatch(/\.blur\(\)/);
  });
});

describe("the wait after the last key", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("asks once, for the last query, after the wait", async () => {
    const search = vi.fn(async (q: string) => HITS.filter((h) => h.name.toLowerCase().includes(q)));
    const answers: SearchAnswer[] = [];
    const run = waitedSearch(search, (a) => answers.push(a));
    run.ask("a", SEARCH_WAIT_MS);
    await vi.advanceTimersByTimeAsync(SEARCH_WAIT_MS - 1);
    run.ask("ac", SEARCH_WAIT_MS);
    await vi.advanceTimersByTimeAsync(SEARCH_WAIT_MS - 1);
    expect(search).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    expect(search).toHaveBeenCalledTimes(1);
    expect(search).toHaveBeenCalledWith("ac");
    expect(answers).toEqual([{ query: "ac", hits: [HITS[0]], error: null }]);
  });

  it("drops an answer older than the last query (M17)", async () => {
    let first!: (h: SearchHit[]) => void;
    const search = vi.fn((q: string) => (q === "slow"
      ? new Promise<SearchHit[]>((r) => { first = r; })
      : Promise.resolve([HITS[1]])));
    const answers: SearchAnswer[] = [];
    const run = waitedSearch(search, (a) => answers.push(a));
    run.ask("slow", 0);
    await vi.advanceTimersByTimeAsync(0);
    run.ask("fast", 0);
    await vi.advanceTimersByTimeAsync(0);
    first([HITS[0]]);
    await vi.advanceTimersByTimeAsync(0);
    expect(answers).toEqual([{ query: "fast", hits: [HITS[1]], error: null }]);
  });

  it("gives a failed search as an answer with its error, and stop drops the rest", async () => {
    const boom = new Error("no");
    const answers: SearchAnswer[] = [];
    const run = waitedSearch(() => Promise.reject(boom), (a) => answers.push(a));
    run.ask("x", 0);
    await vi.advanceTimersByTimeAsync(0);
    expect(answers).toEqual([{ query: "x", hits: [], error: boom }]);
    const thrown = waitedSearch(() => { throw boom; }, (a) => answers.push(a));
    thrown.ask("y", 0);
    await vi.advanceTimersByTimeAsync(0);
    expect(answers[1]).toEqual({ query: "y", hits: [], error: boom });
    run.ask("z", 50);
    run.stop();
    await vi.advanceTimersByTimeAsync(100);
    expect(answers).toHaveLength(2);
  });
});

describe("the list", () => {
  const base = { query: "", hits: [] as SearchHit[], settled: null, failed: null, searchEmpty: false, value: null, clearable: false };

  it("shows nothing before a search, and the first records with searchEmpty", () => {
    expect(pickerList({ ...base, hits: HITS }).rows).toEqual([]);
    expect(pickerList({ ...base, hits: HITS }).hasList).toBe(false);
    expect(pickerList({ ...base, hits: HITS, searchEmpty: true, settled: "" }).rows.map((r) => r.label)).toEqual(["Acme", "Bosch", "Cipla"]);
  });

  it("says No match for a typed search with no hit, and never while the search runs", () => {
    expect(pickerList({ ...base, query: "zz", settled: "zz" }).hasList).toBe(true);
    expect(pickerList({ ...base, query: "zz", settled: "z" }).hasList).toBe(false);
    expect(NO_MATCH_TEXT).toBe("No match.");
  });

  it("shows the words of a failed search as the status", () => {
    const out = pickerList({ ...base, query: "a", settled: "a", failed: "Search failed" });
    expect(out.status).toBe("Search failed");
    expect(out.hasList).toBe(true);
  });

  it("draws the hint of a hit as the muted line of its row, and a hit with no hint as before", () => {
    const rows = searchRows([{ id: "a@x.io", name: "Ada", hint: "a@x.io" }, HITS[0]], null, undefined, false);
    expect(rows[0]).toEqual({ id: "a@x.io", label: "Ada", description: "a@x.io" });
    expect(rows[1]).toEqual({ id: "a", label: "Acme" });
  });

  it("ends with one Clear row only when a value is held and the picker clears", () => {
    expect(searchRows(HITS, HITS[0], "User", true).at(-1)).toEqual({ id: CLEAR_ROW, label: "Clear", icon: "X" });
    expect(searchRows(HITS, HITS[0], "User", false)).toHaveLength(3);
    expect(searchRows(HITS, null, "User", true)).toHaveLength(3);
  });
});

describe("the box", () => {
  const draw = (over: Record<string, unknown> = {}) => renderToStaticMarkup(createElement(SearchPicker, {
    label: "Customer", placeholder: "Search by name…", search: async () => [], value: null, onChange: () => {}, ...over,
  }));

  it("is one combobox that names its list, with no raw control", () => {
    const html = draw({ id: "f-customer", "aria-label": "Search for customer" });
    expect(html).toMatch(/<input[^>]*role="combobox"/);
    expect(html).toContain('aria-autocomplete="list"');
    expect(html).toContain('aria-expanded="false"');
    expect(html).toContain('aria-label="Search for customer"');
    expect(html).toContain('id="f-customer"');
    expect(html).toContain('placeholder="Search by name…"');
    expect(html).not.toContain("<select");
  });

  it("carries the form's error, description and required state", () => {
    const html = draw({ invalid: true, describedBy: "f-err f-warn", required: true });
    expect(html).toContain('aria-invalid="true"');
    expect(html).toContain('aria-describedby="f-err f-warn"');
    expect(html).toContain('aria-required="true"');
    const plain = draw();
    expect(plain).not.toContain("aria-invalid");
    expect(plain).not.toContain("aria-label=");
  });

  it("takes the danger border and more classes only when the caller asks", () => {
    const input = (html: string) => html.match(/<input[^>]*>/)?.[0] ?? "";
    const refused = input(draw({ refused: true, className: "max-sm:min-h-11" }));
    expect(refused).toContain('data-refused="true"');
    expect(refused).toContain("max-sm:min-h-11");
    expect(input(draw())).not.toContain("data-refused");
  });

  it("opens the list on a focus unless the caller says no, and a key or a click still opens it", () => {
    const src = readFileSync(new URL("./SearchPicker.tsx", import.meta.url), "utf-8");
    expect(src).toContain("openOnFocus = true,");
    expect(src).toMatch(/onFocus=\{\(\) => \{\s+setEditing\(true\);\s+if \(openOnFocus\) setOpen\(true\);/);
    expect(src).toMatch(/onClick=\{\(\) => \{\s+setEditing\(true\);\s+setOpen\(true\);/);
  });

  it("shows the name of a held value, and a note while the list is closed", () => {
    const html = draw({ value: HITS[1], note: "Contacts at Acme come first." });
    expect(html).toContain('value="Bosch"');
    expect(html).toContain("Contacts at Acme come first.");
  });
});
