// CAL-UX-2 (task 6015): the bar keeps words on each tool from 1280 px, and at most two lines stand above the grid.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const view = readFileSync(join(__dirname, "CalendarView.tsx"), "utf-8");
const tools = view.slice(view.indexOf("const dayTools = ("), view.indexOf("// The notices above the grid"));

describe("the Calendar bar", () => {
  it("draws no tool as an icon alone: no word is hidden below 2xl", () => {
    expect(tools).not.toMatch(/hidden (2xl|xl|lg|md|sm):inline/);
    expect(tools).not.toMatch(/sr-only/);
  });
  it("names each tool in words", () => {
    for (const w of ['label="Plan my day"', 'label="New"', "Settings", "{m}"]) expect(tools).toContain(w);
  });
  it("leaves the due soon count to the side panel", () => {
    expect(tools).not.toMatch(/due soon/i);
  });
  it("has one line of notices and one now-and-next line above the grid, and no other strip", () => {
    const above = view.slice(view.indexOf("<NowNextBar"), view.indexOf("<TimeGrid") > 0 ? view.indexOf("<TimeGrid") : undefined);
    expect(above.match(/<NoticeLine/g)).toHaveLength(1);
    expect(above.match(/<NowNextBar/g)).toHaveLength(1);
    expect(above).not.toMatch(/<NewInvites|<ConnectPrompt|<StartupBanner/);
  });
});

// CAL-UX-5 (task 6083): a phone has no side panel, so its Calendars list opens as a sheet.
describe("the Calendars list on a phone", () => {
  it("has a Calendars button in the phone tools that opens a sheet with the shared list", () => {
    expect(tools).toMatch(/isMobile && \([\s\S]*setCalSheet\(true\)[\s\S]*Calendars/);
    const sheet = view.slice(view.indexOf("{calSheet && ("), view.indexOf("{externalOpen && ("));
    expect(sheet).toContain('placement="sheet"');
    expect(sheet).toContain("<CalendarsTab");
    expect(sheet).toContain("onToggle={toggleCalendar}");
  });
});

describe("the New event window", () => {
  it("warns of a clash with an event of a hidden calendar", () => {
    const window = view.slice(view.indexOf("<NewEventModal"), view.indexOf("{sheet && ("));
    expect(window).toContain("busy={eventsOfMyTime}");
    expect(view).toMatch(/const eventsOfMyTime = \[\.\.\.externals, \.\.\.readAll\.filter/);
    expect(view).not.toContain("busy={externals}");
  });
});
