// The journey strip of a lead and of a deal (CRX 5a, task 6105): the words, the fold and the wiring.
import { readFileSync } from "node:fs";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import {
  cellLine,
  cellMarks,
  cellTitle,
  emptyLine,
  hasJourney,
  JOURNEY_LAST,
  journeyHidden,
  journeyNotes,
  otherRecord,
  type Journey,
  type JourneyItem,
} from "../lib/journey";
import * as api from "../lib/api";
import { JourneyView } from "./JourneyStrip";
import { RecordPage } from "./RecordSheet";

const read = (rel: string) => readFileSync(new URL(rel, import.meta.url), "utf-8");
const DAY = 86_400;
const item = (over: Partial<JourneyItem> = {}): JourneyItem => ({
  kind: "stage", half: "deal", stage: "Meet", gone: false, at: "2026-10-01T06:30:00Z", seconds: 3 * DAY,
  basis: "recorded", note: null, now: false, outcome: null, lost_reason: null, reopened: false, ...over,
});
const journey = (items: JourneyItem[]): Journey => ({
  lead: { id: "l1", name: "Asha" }, deal: { id: "d1", name: "Machine" }, items,
});
const noop = () => {};
const draw = (j: Journey | null, over: Record<string, unknown> = {}) =>
  renderToStaticMarkup(createElement(JourneyView, { journey: j, entity: "deals", onOpen: noop, ...over }));

describe("the words of one cell", () => {
  it("says the day and the length of a visit", () => {
    expect(cellLine(item())).toMatch(/1 Oct.* · 3 days$/);
    expect(cellLine(item({ now: true }))).toMatch(/3 days so far$/);
  });
  it("says an estimate and an unknown time in plain words", () => {
    expect(cellLine(item({ basis: "estimated" }))).toMatch(/About 3 days$/);
    expect(cellLine(item({ at: null, seconds: null, basis: "unknown" }))).toBe("Time not known");
  });
  it("gives the end no length", () => {
    const won = item({ outcome: "won", seconds: null });
    expect(cellLine(won)).not.toContain("not known");
    expect(cellMarks(won)).toEqual([{ text: "Won", tone: "success" }]);
    expect(cellMarks(item({ outcome: "lost", lost_reason: "Price" }))[0]?.text).toBe("Lost: Price");
    expect(cellMarks(item({ now: true, reopened: true, gone: true })).map((m) => m.text)).toEqual([
      "Opened again", "Deleted stage",
    ]);
  });
  it("says where the lead became a deal", () => {
    const turn = item({ kind: "converted", stage: "Qualified", seconds: null });
    expect(cellTitle(turn)).toBe("Became a deal");
    expect(cellLine(turn)).toMatch(/from Qualified$/);
  });
  it("says each note once", () => {
    expect(journeyNotes([item({ note: "a" }), item({ note: "b" }), item({ note: "a" }), item()])).toEqual(["a", "b"]);
  });
});

describe("the fold of a long journey", () => {
  const many = Array.from({ length: 20 }, (_, i) => item({ stage: `S${i}` }));
  it("shows the last four on a panel, and counts the rest", () => {
    expect(JOURNEY_LAST).toBe(4);
    expect(journeyHidden(many, false)).toBe(16);
    expect(journeyHidden(many, true)).toBe(0);
    expect(journeyHidden(many.slice(0, 4), false)).toBe(0);
  });
  it("folds the first cells, and a wide page still shows each one", () => {
    const html = draw(journey(many));
    const cells = html.match(/<li [^>]*>/g) ?? [];
    expect(cells).toHaveLength(20);
    expect(cells.map((c) => c.includes("hidden @lg:block"))).toEqual(many.map((_, i) => i < 16));
    expect(html).toMatch(/<ol[^>]*@lg:flex @lg:snap-x @lg:overflow-x-auto/);
    expect(html).toMatch(/<ol[^>]*tabindex="0"/);
  });
  it("draws a button that opens it", () => {
    expect(draw(journey(many))).toMatch(/<button[^>]*aria-expanded="false"[^>]*>[\s\S]*Show 16 earlier/);
    const open = draw(journey(many), { all: true });
    expect(open).toContain("Show fewer");
    expect(open).not.toContain("hidden @lg:block");
  });
});

describe("the strip", () => {
  it("marks the stage of now for a screen reader, and is a list in a region", () => {
    const html = draw(journey([item(), item({ stage: "Quote", now: true })]));
    expect(html).toMatch(/<section aria-label="Journey"/);
    expect(html.match(/aria-current="step"/g)).toHaveLength(1);
    // "Now" is in the title of the cell.
    expect(html).toMatch(/<li aria-current="step"[^>]*><p [^>]*>Quote<span[\s\S]*?Now<\/span><\/span><\/p>/);
  });
  it("links the other record", () => {
    const j = journey([item(), item({ kind: "converted", stage: null })]);
    expect(otherRecord(j, "deals")).toEqual({ entity: "leads", id: "l1", label: "Open the lead" });
    expect(otherRecord(j, "leads")).toEqual({ entity: "deals", id: "d1", label: "Open the deal" });
    expect(otherRecord({ ...j, deal: null }, "leads")).toBeNull();
    expect(draw(j)).toContain("Open the lead");
  });
  it("gives a record with no move a useful sentence", () => {
    expect(emptyLine([item({ now: true })], "deals")).toMatch(/No moves recorded yet.*this deal goes through/);
    expect(emptyLine([], "leads")).toMatch(/this lead/);
    expect(emptyLine([item(), item()], "deals")).toBeNull();
    expect(emptyLine([item({ outcome: "lost" })], "deals")).toBeNull();
    expect(draw(journey([item({ now: true })]))).toContain("No moves recorded yet");
    // A note says why already, so the sentence stays out.
    const noted = draw(journey([item({ now: true, note: "An estimate." })]));
    expect(noted).toContain("An estimate.");
    expect(noted).not.toContain("No moves recorded yet");
  });
  it("holds two rows of cells while it reads", () => {
    const html = draw(null);
    expect(html.match(/animate-pulse/g)).toHaveLength(4);
    expect(html).toContain('aria-label="Reading the journey"');
  });
  it("says a failure with a way out, and draws no list", () => {
    const html = draw(null, { failed: true });
    expect(html).toContain("did not load");
    expect(html).toContain("Try again");
    expect(html).not.toContain("<ol");
  });
  it("keeps the 12 px floor", () => {
    expect(read("./JourneyStrip.tsx")).not.toMatch(/text-\[1[01]px\]|text-\[9px\]/);
  });
});

describe("the wiring", () => {
  it("is on a lead and a deal only", () => {
    expect(["leads", "deals", "contacts", "organizations"].filter(hasJourney)).toEqual(["leads", "deals"]);
  });
  it("calls the route of the record", async () => {
    const fetch = vi.fn(async () => new Response(JSON.stringify(journey([]))));
    vi.stubGlobal("fetch", fetch);
    await api.getJourney("deals", "d1");
    vi.unstubAllGlobals();
    expect(fetch.mock.calls[0]?.[0 as never]).toBe("/api/crm/deals/d1/journey");
  });
  it("shows only with the flag of the server", () => {
    expect(read("../page.tsx")).toContain("journey={journeyFlag}");
    expect(read("../lib/useCrmMode.ts")).toMatch(/useJourneyFlag[\s\S]{0,80}journey === true/);
    expect(read("./RecordSheet.tsx")).toContain("journey && hasJourney(entity) ?");
  });
  const page = (over: Record<string, unknown>) =>
    renderToStaticMarkup(
      createElement(RecordPage, {
        entity: "deals", record: { id: "d1", name: "Machine" }, statuses: [], timeline: [], dealContacts: [],
        saving: false, fieldDefs: null, tab: "overview", onTab: noop, companyName: null, onPatch: noop,
        onMoveStatus: noop, onLog: noop, onToggleTask: noop, onConvert: noop, onSetPrimary: noop, onDetach: noop,
        onOpenContact: noop, ...over,
      } as never),
    );
  it("is at the top of Overview, and with the flag off the page is the page of before", () => {
    const strip = createElement("i", { id: "strip" });
    expect(page({ journey: strip })).toContain('<i id="strip">');
    expect(page({ journey: strip, tab: "timeline" })).not.toContain("strip");
    expect(page({ journey: null })).toBe(page({}));
    expect(page({ journey: strip }).replace('<i id="strip"></i>', "")).toBe(page({}));
  });
});
