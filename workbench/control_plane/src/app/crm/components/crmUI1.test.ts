// CRM-UI-1 (task 3705): the operator editors of the CRM filter panel.
//
// Spec: project-docs/specs/crm_platform.md section 21.3, the row CRM-UI-1,
// and its acceptance list. The runner has no DOM, so a click cannot run here.
// Each decision of a click lives in a pure function, and this file tests it
// there. A source check holds the wire that a pure test cannot see.
//
// The pins of acceptance 2 (each request of a view with no word is the
// request of main) are in `crmUI1Pin.test.ts`.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

import { setCustom, setWord } from "@/lib/filterModel";

import { asFieldLayout, type FieldLayout } from "../lib/fieldLayout";
import type { FieldDef } from "../lib/fields";
import {
  activeCount,
  customFilters,
  keepDropped,
  listCount,
  listGate,
  numberFilterValue,
  pruneFilters,
  wordInputValue,
} from "../lib/filterBar";
import { activeFilterChips, filterFields, removeFilter, removedNote } from "../lib/filterFields";
import {
  CORE_WORDS,
  CORE_WORDS_BY_TYPE,
  MAX_CUSTOM_WORDS,
  MAX_WORD_VALUE,
  OFFERED_WORDS,
  clearField,
  opOf,
  parseWordName,
  pruneWords,
  putWord,
  skippedWordNames,
  viewUpdateBlock,
  wordHint,
  wordKindOf,
  wordOps,
  wordRoom,
  wordValueOk,
} from "../lib/filterWords";
import { exportQuery, extraQuery, listQuery, queryString } from "../lib/filters";
import { moduleListQuery } from "../lib/modules";
import {
  applyView,
  captureView,
  clearFilters,
  stateOf,
  viewDiverges,
  type SavedView,
} from "../lib/savedViews";
import { FIELD_TYPES } from "../lib/fieldLayout";
import { DEFAULT_VIEW, parseView, selectTab, serializeView, type CrmView } from "../lib/urlState";

function def(key: string, type: string, extra: Partial<FieldDef> = {}): FieldDef {
  return {
    key,
    label: key[0].toUpperCase() + key.slice(1),
    type,
    options: type === "select" || type === "multiselect" ? ["North", "East", "South"] : null,
    position: 0,
    visible: true,
    source: "native",
    is_system: false,
    retired: false,
    ...extra,
  } as unknown as FieldDef;
}

const REGION = def("region", "select");
const TAGS = def("tags", "multiselect");
const NOTES = def("notes", "text");
const MAIL = def("mail", "email");
const SCORE = def("score", "number");
const SHARE = def("share", "percent");
const DUE = def("due", "date");
const SEEN = def("seen", "datetime");
const PAID = def("paid", "boolean");
const PARTNER = def("partner", "lookup");
const NAME = def("name", "text", { is_system: true });
const OLD = def("old", "text", { retired: true } as Partial<FieldDef>);

const DEFS = [REGION, TAGS, NOTES, MAIL, SCORE, SHARE, DUE, SEEN, PAID, PARTNER, NAME, OLD];

function layout(words: boolean, studio = true): FieldLayout {
  return asFieldLayout({
    entity: "leads",
    sections: [],
    fields: DEFS,
    studio,
    studio_admin: false,
    ...(words ? { words_on: true } : {}),
  });
}

const LEADS: CrmView = { ...DEFAULT_VIEW, tab: "leads", layout: "list" };

function saved(entity: SavedView["entity"], filters: SavedView["filters"], extra = {}): SavedView {
  return {
    id: "v1",
    name: "View",
    shared: false,
    mine: true,
    entity,
    owner_email: "me@example.com",
    layout: "list",
    filters,
    sort: null,
    columns: null,
    pipeline_id: null,
    ...extra,
  } as unknown as SavedView;
}

describe("acceptance 1: the layout signal", () => {
  it("reads words_on only when it is true", () => {
    expect(layout(true).words_on).toBe(true);
    expect(Object.hasOwn(layout(false), "words_on")).toBe(false);
    const odd = asFieldLayout({ sections: [], fields: [], words_on: "yes" });
    expect(Object.hasOwn(odd, "words_on")).toBe(false);
  });
});

describe("acceptance 2: with words_on absent, the panel draws the controls of main", () => {
  it("offers the same custom filters with words off", () => {
    expect(customFilters(DEFS, true, false)).toEqual(customFilters(DEFS, true));
    expect(customFilters(DEFS, false, false).map((f) => f.def.key)).toEqual(["region", "tags"]);
  });

  it("the studio off offers picklists only, also with words on", () => {
    expect(customFilters(DEFS, false, true).map((f) => f.kind)).toEqual(["options", "options"]);
  });
});

describe("acceptance 3: the editors by type", () => {
  it("adds text, percent and datetime only with the studio and the words", () => {
    const kinds = Object.fromEntries(customFilters(DEFS, true, true).map((f) => [f.def.key, f.kind]));
    expect(kinds).toEqual({
      region: "options",
      tags: "options",
      notes: "text",
      mail: "text",
      score: "number",
      share: "number",
      due: "date",
      seen: "datetime",
      paid: "boolean",
    });
    const off = customFilters(DEFS, true, false).map((f) => f.def.key);
    expect(off).not.toContain("notes");
    expect(off).not.toContain("share");
    expect(off).not.toContain("seen");
  });

  it("a lookup and a fixed column take no word", () => {
    expect(wordKindOf(PARTNER)).toBeNull();
    expect(wordKindOf(NAME)).toBeNull();
    expect(customFilters(DEFS, true, true).map((f) => f.def.key)).not.toContain("partner");
  });

  it("names the operators of each kind", () => {
    const labels = (kind: Parameters<typeof wordOps>[0]) => wordOps(kind).map((o) => o.label);
    expect(labels("options")).toEqual([
      "is one of",
      "contains",
      "starts with",
      "is not",
      "is empty",
      "is not empty",
    ]);
    expect(labels("text")).toEqual(["contains", "starts with", "is not", "is empty", "is not empty"]);
    // A number and a datetime take no "is not": `.not` compares the stored
    // text (verify round 1, P1-1 and P2-3).
    expect(labels("number")).toEqual([
      "equals",
      "at least",
      "at most",
      "between",
      "is empty",
      "is not empty",
    ]);
    expect(labels("date")).toEqual(["on", "from", "to", "between", "is not", "is empty", "is not empty"]);
    expect(labels("datetime")).toEqual(["from", "to", "between", "is empty", "is not empty"]);
    expect(labels("boolean")).toEqual(["is empty", "is not empty"]);
  });

  it("each word sends its own name on the list", () => {
    let view = putWord(LEADS, "region", ".has", "nor");
    view = putWord(view, "notes", ".starts", "Call");
    view = putWord(view, "score", ".from", "10", [".to"]);
    view = putWord(view, "score", ".to", "20", [".from"]);
    view = putWord(view, "due", ".not", "2026-12-01");
    view = putWord(view, "paid", ".empty", "true");
    const q = listQuery("leads", view);
    expect(q["custom.region.has"]).toBe("nor");
    expect(q["custom.notes.starts"]).toBe("Call");
    expect(q["custom.score.from"]).toBe("10");
    expect(q["custom.score.to"]).toBe("20");
    expect(q["custom.due.not"]).toBe("2026-12-01");
    expect(q["custom.paid.empty"]).toBe("true");
  });

  it("one of stays the .in of CRM-UI-1a, and a word clears the picks of its field", () => {
    const picked = setCustom(LEADS, "region", "North");
    expect(listQuery("leads", picked)["custom.region.in"]).toBe("North");
    const worded = putWord(picked, "region", ".has", "nor");
    expect(worded.custom).toEqual({});
    expect(listQuery("leads", worded)["custom.region.in"]).toBeUndefined();
  });

  it("a change of operator restores the operator of the view", () => {
    expect(opOf(putWord(LEADS, "score", ".from", "1"), "score", "number")).toBe("from");
    const both = putWord(putWord(LEADS, "score", ".from", "1", [".to"]), "score", ".to", "5", [".from"]);
    expect(opOf(both, "score", "number")).toBe("between");
    expect(opOf(putWord(LEADS, "paid", ".empty", "false"), "paid", "boolean")).toBe("filled");
    expect(opOf(LEADS, "region", "options")).toBe("in");
    expect(opOf(LEADS, "notes", "text")).toBe("has");
  });
});

describe("acceptance 4: no refused word", () => {
  it("the panel offers no word that the type does not take, and never .gt, .lt or .in", () => {
    for (const [kind, words] of Object.entries(OFFERED_WORDS)) {
      for (const word of words) {
        expect(CORE_WORDS as readonly string[]).toContain(word);
        expect([".gt", ".lt", ".in"]).not.toContain(word);
      }
      void kind;
    }
    for (const d of DEFS) {
      const kind = wordKindOf(d);
      if (!kind) continue;
      for (const word of OFFERED_WORDS[kind]) expect(CORE_WORDS_BY_TYPE[d.type]).toContain(word);
    }
  });

  it("the table names each field type of the studio", () => {
    expect(Object.keys(CORE_WORDS_BY_TYPE).sort()).toEqual([...FIELD_TYPES].sort());
  });

  it(".empty sends exactly true or false", () => {
    expect(wordValueOk(PAID, ".empty", "true", numberFilterValue)).toBe(true);
    expect(wordValueOk(PAID, ".empty", "false", numberFilterValue)).toBe(true);
    expect(wordValueOk(PAID, ".empty", "yes", numberFilterValue)).toBe(false);
    expect(wordValueOk(PAID, ".empty", "True", numberFilterValue)).toBe(false);
  });

  it("a number goes through numberFilterValue and a date is YYYY-MM-DD", () => {
    expect(wordInputValue(SCORE, "number", "1,20,000")).toBe("120000");
    expect(wordInputValue(SCORE, "number", "ten")).toBeNull();
    expect(wordInputValue(DUE, "date", "2026-12-01")).toBe("2026-12-01");
    expect(wordInputValue(DUE, "date", "1 Dec")).toBeNull();
    expect(wordValueOk(SCORE, ".from", "1,000", numberFilterValue)).toBe(false);
    expect(wordValueOk(SCORE, ".from", "1000", numberFilterValue)).toBe(true);
    expect(wordValueOk(SEEN, ".to", "2026-12-01T10:00", numberFilterValue)).toBe(false);
  });

  it("a value is never blank and at most 200 characters", () => {
    expect(wordInputValue(NOTES, "text", "   ")).toBe("");
    expect(wordInputValue(NOTES, "text", "x".repeat(MAX_WORD_VALUE))).toBe("x".repeat(200));
    expect(wordInputValue(NOTES, "text", "x".repeat(MAX_WORD_VALUE + 1))).toBeNull();
    expect(putWord(LEADS, "notes", ".has", "x".repeat(201))).toBe(LEADS);
    expect(wordValueOk(NOTES, ".has", " ", numberFilterValue)).toBe(false);
    // An empty value removes the word, so no blank value is ever sent.
    const one = putWord(LEADS, "notes", ".has", "acme");
    expect(putWord(one, "notes", ".has", "").words).toBeUndefined();
  });

  it("a view holds at most 20 words", () => {
    expect(MAX_CUSTOM_WORDS).toBe(20);
    let view = LEADS;
    for (let i = 0; i < 25; i += 1) view = putWord(view, `f${i}`, ".has", "a");
    expect(Object.keys(view.words ?? {})).toHaveLength(20);
    // A change of a word that the view holds still works when it is full.
    expect(putWord(view, "f0", ".has", "b").words?.["f0.has"]).toBe("b");
  });

  it(".not takes one value", () => {
    const view = putWord(putWord(LEADS, "region", ".not", "North"), "region", ".not", "East");
    expect(view.words).toEqual({ "region.not": "East" });
  });
});

describe("acceptance 5: words go out only through extraQuery", () => {
  const view = putWord({ ...LEADS }, "region", ".has", "nor");

  it("the core list, both boards and the export carry the word", () => {
    expect(extraQuery("leads", view)["custom.region.has"]).toBe("nor");
    expect(extraQuery("deals", { ...view, tab: "deals" })["custom.region.has"]).toBe("nor");
    expect(exportQuery("leads", view)["custom.region.has"]).toBe("nor");
  });

  it("a module list carries no word", () => {
    const moduleView = { ...view, tab: "module" as const, module: "Products" };
    expect(queryString(moduleListQuery(moduleView))).not.toContain("custom.region.has");
    expect(parseView("tab=module&module=Products&cw.region.has=nor").words).toBeUndefined();
  });

  it("a module view save carries no custom_words", () => {
    const moduleView = { ...view, tab: "module" as const, module: "Products" };
    expect(captureView(moduleView, null, null).filters.custom_words).toBeUndefined();
  });

  it("no other client reads the words", () => {
    const here = fileURLToPath(new URL(".", import.meta.url));
    const read = (path: string) => readFileSync(`${here}${path}`, "utf8");
    // The one reader of `view.words` on the wire is `extraQuery`.
    const filters = read("../lib/filters.ts");
    expect(filters.match(/view\.words/g)).toHaveLength(1);
    for (const path of ["../lib/modules.ts", "../lib/related.ts", "../lib/reports.ts", "../lib/api.ts"]) {
      expect(read(path)).not.toMatch(/\.words\b|custom_words/);
    }
  });
});

describe("acceptance 6: the round trip", () => {
  const view = putWord(
    putWord(putWord(LEADS, "region", ".has", "nor"), "score", ".from", "10", [".to"]),
    "score",
    ".to",
    "20",
    [".from"],
  );

  it("a save writes filters.custom_words", () => {
    expect(captureView(view, null, null).filters.custom_words).toEqual({
      "region.has": "nor",
      "score.from": "10",
      "score.to": "20",
    });
  });

  it("opening the view restores the same words, chips and request", () => {
    const state = captureView(view, null, null);
    const opened = applyView(saved("leads", state.filters));
    expect(opened.words).toEqual(view.words);
    expect(listQuery("leads", opened)).toEqual(listQuery("leads", view));
    const fields = filterFields("leads", customFilters(DEFS, true, true));
    expect(activeFilterChips(opened, fields)).toEqual(activeFilterChips(view, fields));
    expect(viewDiverges(saved("leads", state.filters), captureView(opened, null, null))).toBe(false);
  });

  it("a reload keeps the words in the URL", () => {
    const qs = serializeView(view);
    expect(qs).toContain("cw.region.has=nor");
    expect(parseView(qs).words).toEqual(view.words);
    // A comma stays in the value of a word.
    const comma = putWord(LEADS, "notes", ".has", "a,b");
    expect(parseView(serializeView(comma)).words).toEqual({ "notes.has": "a,b" });
  });

  it("one chip for each word, and removing one removes only that word", () => {
    const fields = filterFields("leads", customFilters(DEFS, true, true));
    const chips = activeFilterChips(view, fields, 2026);
    expect(chips.map((c) => c.label)).toEqual([
      "Region: contains nor",
      "Score: at least 10",
      "Score: at most 20",
    ]);
    expect(chips.every((c) => c.open?.startsWith("custom:"))).toBe(true);
    const less = removeFilter(view, "word:score.to");
    expect(less.words).toEqual({ "region.has": "nor", "score.from": "10" });
  });

  it("names a date, an empty word and a picklist value in the chip", () => {
    const fields = filterFields("leads", customFilters(DEFS, true, true));
    let v = putWord(LEADS, "due", ".from", "2026-10-01", [".to"]);
    v = putWord(v, "paid", ".empty", "false");
    v = putWord(v, "region", ".not", "North");
    expect(activeFilterChips(v, fields, 2026).map((c) => c.label)).toEqual([
      "Due: from 1 Oct",
      "Paid: is not empty",
      "Region: is not North",
    ]);
  });

  it("Clear, a new tab and clearing one field drop the words", () => {
    expect(clearFilters(view).words).toBeUndefined();
    expect(selectTab(view, "deals").words).toBeUndefined();
    expect(clearField(view, "score").words).toEqual({ "region.has": "nor" });
    expect(activeCount(view)).toBe(3);
  });
});

describe("acceptance 7: a view with words read with the flag off", () => {
  it("opens with no word, and names each skipped word", () => {
    const read = saved("leads", { custom_words: {} }, { skipped_filters: ["region.has", "score.from", "gone"] });
    const opened = applyView(read);
    expect(opened.words).toBeUndefined();
    expect(Object.keys(listQuery("leads", opened)).some((k) => k.includes(".has"))).toBe(false);
    // The empty map of the read is no change of the view.
    expect(stateOf(read).filters).toEqual({});
    expect(skippedWordNames(read.skipped_filters, DEFS)).toEqual(["Region (contains)", "Score (at least)"]);
  });

  it("a URL with words while words_on is absent drops them before the fetch, and names them", () => {
    const view = parseView("tab=leads&layout=list&cw.region.has=nor&cw.score.from=10&cf.region=North");
    const pruned = pruneFilters(view, DEFS, false, layout(false));
    expect(pruned.view.words).toBeUndefined();
    expect(pruned.removed).toEqual(["Region (contains)", "Score (at least)"]);
    expect(pruned.unchecked).toBe(false);
    expect(listQuery("leads", pruned.view)).toEqual(listQuery("leads", { ...view, words: undefined }));
  });

  it("a word on a retired field or a changed type goes and is named", () => {
    const view = parseView(
      "tab=leads&cw.old.has=x&cw.notes.from=2026-01-01&cw.partner.has=a&cw.name.has=b&cw.region.has=nor",
    );
    const pruned = pruneFilters(view, DEFS, false, layout(true));
    expect(pruned.view.words).toEqual({ "region.has": "nor" });
    expect(pruned.removed).toEqual(["Old (contains)", "Notes (from)", "Partner (contains)", "Name (contains)"]);
  });

  it("checks each value against the type", () => {
    const words = { "score.from": "1,000", "paid.empty": "yes", "due.to": "2026-13", "notes.has": "ok" };
    expect(pruneWords(words, layout(true), numberFilterValue).words).toEqual({ "notes.has": "ok" });
  });
});

describe("acceptance 8: the layout loading or failed", () => {
  it("keeps the words and sends nothing, so the list is never read wider", () => {
    const view = parseView("tab=leads&cw.region.has=nor");
    const pruned = pruneFilters(view, DEFS, false, null);
    expect(pruned.unchecked).toBe(true);
    expect(pruned.view.words).toEqual({ "region.has": "nor" });
    expect(pruned.removed).toEqual([]);
  });

  it("a view with no word needs no layout", () => {
    const pruned = pruneFilters(LEADS, DEFS, false, null);
    expect(pruned).toEqual({ view: LEADS, removed: [], unchecked: false });
  });

  it("the page waits for the layout and reads nothing while it is unchecked", () => {
    const here = fileURLToPath(new URL(".", import.meta.url));
    const page = readFileSync(`${here}../page.tsx`, "utf8");
    expect(page).toContain("const listHeld = waitingForDefs || waitingForLayout || unchecked;");
    expect(page).toContain("if (listHeld) return;");
    expect(page).toContain("const wordLayout = fieldLayout.loading ? null : fieldLayout.layout;");
    expect(page).toContain("skippedWordNames(viewActions.active?.skipped_filters, filterDefs)");
  });
});

describe("the parse of a word name", () => {
  it("a known key wins over a word, and a word with no key is no word", () => {
    expect(parseWordName("region.has")).toEqual({ key: "region", word: ".has" });
    expect(parseWordName("Notes.has", new Set(["Notes.has"]))).toBeNull();
    expect(parseWordName(".has")).toBeNull();
    expect(parseWordName("region.in")).toBeNull();
  });

  it("setWord keeps the map and drops it when empty", () => {
    const one = setWord(LEADS, "a.has", "x");
    expect(one.words).toEqual({ "a.has": "x" });
    expect(Object.hasOwn(setWord(one, "a.has", ""), "words")).toBe(false);
  });
});

describe("the editor draws through the house controls", () => {
  const here = fileURLToPath(new URL(".", import.meta.url));
  const bar = readFileSync(`${here}FilterBar.tsx`, "utf8");

  it("reads words_on from the layout, never a flag of its own", () => {
    expect(bar).toContain('const words = entity !== null && layout?.words_on === true;');
    expect(bar).toContain("customFilters(layout.fields, true, words)");
  });

  it("draws no word chip off words_on, because the page sends the bar the pruned view", () => {
    // Off `words_on`, `pruneFilters` drops each word, so the view of the bar
    // holds none (verify round 1, P1-2 moved the rule to the page).
    const view = parseView("tab=leads&layout=list&cw.region.has=nor");
    const pruned = pruneFilters(view, DEFS, false, layout(false));
    expect(activeFilterChips(pruned.view, filterFields("leads", customFilters(DEFS, true)))).toEqual([]);
    expect(bar).toContain("const chips = activeFilterChips(view, fields);");
  });

  it("uses SelectButton, Input and Button, and no raw control", () => {
    const word = bar.slice(bar.indexOf("function WordFilter"), bar.indexOf("function EqualsFilter"));
    expect(word).toContain("<SelectButton");
    expect(word).toContain("<Input");
    expect(word).not.toMatch(/<select|<input|<button/);
  });
});

// ── The repair of the verify round 1 (task 3705) ───────────────────────────
//
// The rule of each repair: the screen never shows a filter that the rows do
// not obey, and never sends a filter that the screen does not show.

describe("repair P1-1 and P2-3: no is not where the gateway compares the stored text", () => {
  it("a datetime and a number offer no is not", () => {
    expect(OFFERED_WORDS.datetime).not.toContain(".not");
    expect(OFFERED_WORDS.number).not.toContain(".not");
    expect(wordOps("datetime").map((o) => o.value)).not.toContain("not");
    expect(wordOps("number").map((o) => o.value)).not.toContain("not");
    // A date keeps it: the stored day is the text that the word compares.
    expect(OFFERED_WORDS.date).toContain(".not");
  });

  it("a stored is not on a datetime or a number goes and is named", () => {
    const out = pruneWords(
      { "seen.not": "2026-12-01", "score.not": "55", "share.not": "5", "due.not": "2026-12-01" },
      layout(true),
      numberFilterValue,
    );
    expect(out.words).toEqual({ "due.not": "2026-12-01" });
    expect(out.removed).toEqual(["Seen (is not)", "Score (is not)", "Share (is not)"]);
  });
});

describe("repair P1-2: the chips, the controls and the count show what is sent", () => {
  const here = fileURLToPath(new URL(".", import.meta.url));
  const page = readFileSync(`${here}../page.tsx`, "utf8");
  const bar = readFileSync(`${here}FilterBar.tsx`, "utf8");

  it("a word that the page drops makes no chip, no count and no request", () => {
    const view = parseView("tab=leads&layout=list&cw.paid.not=true&cw.score.from=abc&cw.nosuch.has=x");
    const pruned = pruneFilters(view, DEFS, false, layout(true));
    const fields = filterFields("leads", customFilters(DEFS, true, true));
    expect(activeFilterChips(pruned.view, fields)).toEqual([]);
    expect(activeCount(pruned.view)).toBe(0);
    expect(Object.keys(extraQuery("leads", pruned.view)).filter((k) => k.startsWith("custom."))).toEqual(
      [],
    );
    expect(pruned.removed).toEqual(["Paid (is not)", "Score (at least)", "nosuch (contains)"]);
  });

  it("the page gives the bar the view that it sends, for the words and the picks", () => {
    expect(page).toContain("view={pruned.view}");
    expect(bar).toContain("const chips = activeFilterChips(view, fields);");
  });
});

describe("repair P2-1: a failed layout read sends no word and shows the filter", () => {
  it("the gate holds the list while the definitions still load", () => {
    const view = parseView("tab=leads&layout=list&cw.region.has=nor");
    // The layout read failed at once. The definitions arrive 3 s later.
    const early = pruneFilters(view, null, false, null);
    expect(
      listGate({ view, defsLoading: true, layoutLoading: false, layout: null, pruned: early }),
    ).toEqual({ waitingForDefs: false, waitingForLayout: false, unchecked: true });
    const late = pruneFilters(view, DEFS, false, null);
    expect(
      listGate({ view, defsLoading: false, layoutLoading: false, layout: null, pruned: late }),
    ).toEqual({ waitingForDefs: false, waitingForLayout: false, unchecked: true });
    // While the layout still loads, the page waits and says nothing yet.
    expect(
      listGate({ view, defsLoading: false, layoutLoading: true, layout: null, pruned: late }),
    ).toEqual({ waitingForDefs: false, waitingForLayout: true, unchecked: false });
    // With no word, the gate is the gate of before.
    const bare = pruneFilters(LEADS, DEFS, false, null);
    expect(
      listGate({ view: LEADS, defsLoading: false, layoutLoading: false, layout: null, pruned: bare }),
    ).toEqual({ waitingForDefs: false, waitingForLayout: false, unchecked: false });
  });

  it("the bar draws a chip that removes the unchecked word", async () => {
    const { createElement } = await import("react");
    const { renderToStaticMarkup } = await import("react-dom/server");
    const FilterBar = (await import("./FilterBar")).default;
    const view = parseView("tab=leads&layout=list&cw.region.has=nor");
    const html = renderToStaticMarkup(
      createElement(FilterBar, {
        entity: "leads",
        view,
        onChange: () => undefined,
        owners: [],
        fieldDefs: DEFS,
        unchecked: true,
      }),
    );
    expect(html).toContain("Remove Region: contains nor");
    expect(html).toContain("Could not check the custom filters.");
    expect(removeFilter(view, "word:region.has").words).toBeUndefined();
  });

  it("the page reads the gate, not a second rule", () => {
    const here = fileURLToPath(new URL(".", import.meta.url));
    const page = readFileSync(`${here}../page.tsx`, "utf8");
    expect(page).toContain("listGate({");
  });
});

describe("repair P2-2: Update view never deletes a stored word", () => {
  const stored = saved(
    "leads",
    { custom_words: { "region.has": "nor", "seen.not": "2026-12-01" } },
    { skipped_filters: ["score.from"], name: "North" },
  );

  it("blocks Update view when the view names a skipped or a dropped word", () => {
    const opened = applyView(stored);
    const pruned = pruneFilters(opened, DEFS, false, layout(true));
    const reason = viewUpdateBlock(stored, opened, pruned.view, DEFS);
    expect(reason).toContain("Score (at least)");
    expect(reason).toContain("Seen (is not)");
    expect(reason).toContain("Save view");
  });

  it("a view with no such word updates as before", () => {
    const clean = saved("leads", { custom_words: { "region.has": "nor" } });
    const opened = applyView(clean);
    const pruned = pruneFilters(opened, DEFS, false, layout(true));
    expect(viewUpdateBlock(clean, opened, pruned.view, DEFS)).toBeNull();
    // The member removed a word on purpose: Update view stays open.
    const less = removeFilter(opened, "word:region.has");
    expect(viewUpdateBlock(clean, less, pruneFilters(less, DEFS, false, layout(true)).view, DEFS)).toBeNull();
    expect(viewUpdateBlock(null, opened, pruned.view, DEFS)).toBeNull();
  });

  it("the strip draws Update view off with the reason, and Save view as new", async () => {
    const { createElement } = await import("react");
    const { renderToStaticMarkup } = await import("react-dom/server");
    const ViewChips = (await import("@/components/ViewChips")).default;
    const html = renderToStaticMarkup(
      createElement(ViewChips as never, {
        allLabel: "All leads",
        views: [stored],
        activeId: "v1",
        dirty: "changed",
        isAdmin: false,
        onSelect: () => undefined,
        onSave: async () => undefined,
        onUpdate: async () => undefined,
        onReset: () => undefined,
        onRename: async () => undefined,
        onShare: async () => undefined,
        onDelete: async () => undefined,
        deleteCopy: () => ({ title: "t", body: "b" }),
        updateBlocked: "Update view would delete a filter.",
      }),
    );
    expect(html).toMatch(/<button[^>]*disabled[^>]*>[\s\S]*?Update view/);
    expect(html).toContain("Update view would delete a filter.");
    // "Save view" comes before the button that is off, so a narrow strip shows it.
    expect(html.indexOf("Save view")).toBeLessThan(html.indexOf("Update view"));
  });

  it("the filter row shows the reason on screen", () => {
    const here = fileURLToPath(new URL(".", import.meta.url));
    const page = readFileSync(`${here}../page.tsx`, "utf8");
    expect(page).toContain("viewNote={updateNote}");
  });

  it("the controller refuses the PATCH of a blocked view, and rename and share send no filter", () => {
    const here = fileURLToPath(new URL(".", import.meta.url));
    const src = readFileSync(`${here}../lib/useViewActions.ts`, "utf8");
    expect(src).toContain("if (updateBlocked)");
    expect(src.indexOf("if (updateBlocked)")).toBeLessThan(
      src.indexOf("api.patchView(active.id, captureView("),
    );
    expect(src).toContain("api.patchView(saved.id, { name })");
    expect(src).toContain("api.patchView(saved.id, { shared: !saved.shared })");
  });
});

describe("repair P3: the values, the limit and the notes", () => {
  it("a day is a real day and a number is inside the gateway limit", () => {
    expect(wordValueOk(DUE, ".from", "2026-02-31", numberFilterValue)).toBe(false);
    expect(wordValueOk(SEEN, ".to", "2026-02-28", numberFilterValue)).toBe(true);
    expect(wordValueOk(SCORE, ".from", "1e+101", numberFilterValue)).toBe(false);
    expect(wordValueOk(SCORE, ".from", "1e-101", numberFilterValue)).toBe(false);
    expect(wordValueOk(SCORE, ".from", "1e+100", numberFilterValue)).toBe(true);
    expect(wordValueOk(SCORE, ".from", "0.00012", numberFilterValue)).toBe(true);
    expect(wordInputValue(SCORE, "number", "1e101")).toBeNull();
    expect(wordInputValue(DUE, "date", "2026-02-31")).toBeNull();
  });

  it("at 20 words a new word has no room, and a held word keeps its room", () => {
    let view = LEADS;
    for (let i = 0; i < 20; i += 1) view = putWord(view, `f${i}`, ".has", "a");
    expect(wordRoom(view, "notes", ".has")).toBe(false);
    expect(wordRoom(view, "f0", ".starts")).toBe(true);
    expect(wordRoom(LEADS, "notes", ".has")).toBe(true);
    const one = putWord(putWord(LEADS, "score", ".from", "1", [".to"]), "notes", ".has", "a");
    expect(wordRoom(one, "score", ".to", [".from"])).toBe(true);
  });

  it("a bad value says what to type", () => {
    expect(wordHint("number")).toMatch(/number/);
    expect(wordHint("date")).toMatch(/day/);
  });

  it("an address names each word that it cannot keep", () => {
    const long = "x".repeat(MAX_WORD_VALUE + 1);
    const view = parseView(`tab=leads&cw.notes.has=&cw.mail.has=${long}&cw.region.has=nor`);
    const pruned = pruneFilters(view, DEFS, false, layout(true));
    expect(pruned.view.words).toEqual({ "region.has": "nor" });
    expect(pruned.removed).toEqual(["Notes (contains)", "Mail (contains)"]);
  });

  it("the note reads as one sentence", () => {
    expect(removedNote(["Paid (is not)"], true)).toBe(
      "A filter was removed: Paid (is not). This list cannot apply it.",
    );
    expect(removedNote(["Gone", "Created"], true)).toBe(
      "Filters were removed: Gone, Created. This list cannot apply them.",
    );
  });
});

describe("verify round 2: a filter change keeps what it did not touch", () => {
  const here = fileURLToPath(new URL(".", import.meta.url));
  const page = readFileSync(`${here}../page.tsx`, "utf8");
  const words = layout(true);

  /** The URL that a change of the bar writes, as the page writes it. */
  function change(view: CrmView, edit: (sent: CrmView) => CrmView, mirror = false): CrmView {
    const sent = pruneFilters(view, DEFS, mirror, words).view;
    return keepDropped(view, sent, edit(sent));
  }
  /** The block after the change, a reload and Back: each reads the URL again. */
  function blockAfter(stored: SavedView, url: CrmView): string | null {
    const again = parseView(serializeView(url));
    return viewUpdateBlock(stored, again, pruneFilters(again, DEFS, false, words).view, DEFS);
  }

  it("F1 input 1: a search keeps a dropped word, and Update view stays blocked", () => {
    const stored = saved("leads", { custom_words: { "score.not": "10", "region.has": "nor" } });
    const opened = applyView(stored);
    expect(blockAfter(stored, opened)).toContain("Score (is not)");
    const typed = change(opened, (sent) => ({ ...sent, q: "acme" }));
    expect(typed.q).toBe("acme");
    expect(typed.words).toEqual({ "score.not": "10", "region.has": "nor" });
    expect(blockAfter(stored, typed)).toContain("Score (is not)");
    // The list still sends only the word that it applies.
    expect(pruneFilters(typed, DEFS, false, words).view.words).toEqual({ "region.has": "nor" });
  });

  it("F1 input 2: a removed Region chip keeps the dropped Seen word", () => {
    const stored = saved("leads", { custom_words: { "seen.not": "2026-12-01", "region.has": "nor" } });
    const opened = applyView(stored);
    const less = change(opened, (sent) => removeFilter(sent, "word:region.has"));
    expect(less.words).toEqual({ "seen.not": "2026-12-01" });
    expect(blockAfter(stored, less)).toContain("Seen (is not)");
  });

  it("flag off, Mirror: a change keeps a dropped Created date, so the PATCH keeps it", () => {
    const stored = saved("leads", { created_from: "2026-10-01", owner: "me" });
    const opened = applyView(stored);
    expect(pruneFilters(opened, DEFS, true, null).view.ranges).toEqual({});
    const sent = pruneFilters(opened, DEFS, true, null).view;
    const typed = keepDropped(opened, sent, { ...sent, owner: null });
    expect(typed.ranges).toEqual({ created_from: "2026-10-01" });
    expect(captureView(typed, null, null).filters).toEqual({ created_from: "2026-10-01" });
  });

  it("a pick of a gone field stays, and a pick that the member sets is the member's", () => {
    const view: CrmView = { ...LEADS, custom: { gone: ["x"], region: ["North"] } };
    const kept = change(view, (sent) => setCustom(sent, "region", ""));
    expect(kept.custom).toEqual({ gone: ["x"] });
  });

  it("Clear removes each filter that the list applies, and keeps the dropped ones", () => {
    const stored = saved("leads", { custom_words: { "score.not": "10", "region.has": "nor" }, q: "acme" });
    const cleared = change(applyView(stored), (sent) => clearFilters(sent));
    expect(cleared.q).toBe("");
    expect(cleared.words).toEqual({ "score.not": "10" });
    expect(blockAfter(stored, cleared)).toContain("Score (is not)");
    expect(pruneFilters(cleared, DEFS, false, words).removed).toEqual(["Score (is not)"]);
  });

  it("a view with nothing dropped writes the change as it is", () => {
    const next = { ...LEADS, q: "a" };
    expect(keepDropped(LEADS, LEADS, next)).toBe(next);
  });

  it("a retired pick that the read left out blocks Update view", () => {
    const stored = saved("leads", { owner: "me" }, { skipped_filters: ["old"] });
    const opened = applyView(stored);
    expect(viewUpdateBlock(stored, opened, opened, DEFS)).toContain("Update view would delete Old,");
  });

  it("the page writes each change through keepDropped", () => {
    expect(page).toContain("onChange={(next) => go(keepDropped(view, pruned.view, next))}");
  });
});

describe("verify round 2: the fences of F2 to F5", () => {
  const here = fileURLToPath(new URL(".", import.meta.url));
  const page = readFileSync(`${here}../page.tsx`, "utf8");

  it("F2: the page gives the controller the block", () => {
    const call = page.slice(page.indexOf("useViewActions({"), page.indexOf("const activeSaved"));
    expect(call).toContain("blockUpdate: (active) => viewUpdateBlock(active, view, pruned.view, filterDefs),");
  });

  it("F2: the Update view button is off only while it is blocked", async () => {
    const { createElement } = await import("react");
    const { renderToStaticMarkup } = await import("react-dom/server");
    const ViewChips = (await import("@/components/ViewChips")).default;
    const stored = saved("leads", {}, { name: "North" });
    const updateTag = (updateBlocked: string | null) => {
      const html = renderToStaticMarkup(
        createElement(ViewChips as never, {
          allLabel: "All leads",
          views: [stored],
          activeId: "v1",
          dirty: "changed",
          isAdmin: false,
          onSelect: () => undefined,
          onSave: async () => undefined,
          onUpdate: async () => undefined,
          onReset: () => undefined,
          onRename: async () => undefined,
          onShare: async () => undefined,
          onDelete: async () => undefined,
          deleteCopy: () => ({ title: "t", body: "b" }),
          updateBlocked,
        }),
      );
      const end = html.indexOf("Update view</button>");
      return html.slice(html.lastIndexOf("<button", end), html.indexOf(">", html.lastIndexOf("<button", end)) + 1);
    };
    expect(updateTag("Update view would delete Old.")).toMatch(/\sdisabled=""/);
    expect(updateTag(null)).not.toMatch(/\sdisabled=""/);
  });

  it("F2: an unchecked list shows no count", () => {
    expect(listCount({ board: false, loading: false, unchecked: true, total: 7 })).toBeNull();
    expect(listCount({ board: false, loading: false, unchecked: false, total: 7 })).toBe(7);
    expect(listCount({ board: true, loading: false, unchecked: false, total: 7 })).toBeNull();
    expect(page).toContain("count={listCount({");
  });

  it("F3: Refresh and export send nothing while the list is held", () => {
    const reload = page.slice(page.indexOf("function reload(): void {"), page.indexOf("useLiveRefresh("));
    expect(reload).toContain('if (listHeld && (boardOn || view.tab === "reports" || listEntity)) return;');
    expect(reload.indexOf("if (listHeld")).toBeLessThan(reload.indexOf("store.load"));
    expect(page).toContain("filterEntity && !listHeld");
  });

  it("F4: with words_on absent, the note is the note of main", async () => {
    expect(removedNote(["Created"], false)).toBe("A filter was removed: Created is not available here.");
    const { createElement } = await import("react");
    const { renderToStaticMarkup } = await import("react-dom/server");
    const FilterBar = (await import("./FilterBar")).default;
    const html = renderToStaticMarkup(
      createElement(FilterBar, {
        entity: "leads",
        view: LEADS,
        onChange: () => undefined,
        owners: [],
        fieldDefs: DEFS,
        removed: ["Created"],
      }),
    );
    expect(html).toContain("A filter was removed: Created is not available here.");
  });

  it("F5: the reason shows only where the strip draws Update view", () => {
    expect(page).toContain("viewNote={updateNote}");
    expect(page).toContain(
      'activeSaved && viewActions.dirty === "changed" && canEditView(activeSaved, ctx.isAdmin)',
    );
  });
});
