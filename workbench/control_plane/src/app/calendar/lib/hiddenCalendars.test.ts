// CAL-UX-4 (task 6017): a tick in the side panel hides a calendar on THIS device. It calls no API.
import { readFileSync } from "node:fs";
import { describe, expect, it, vi } from "vitest";

import { shownViews, type ExternalView } from "./externalEntries";
import { HIDDEN_KEY, calendarKey, readHidden, writeHidden } from "./hiddenCalendars";

const read = (f: string) => readFileSync(new URL(f, import.meta.url), "utf8");

function fakeStore(initial?: string) {
  let value = initial ?? null;
  return {
    getItem: () => value,
    setItem: (_k: string, v: string) => {
      value = v;
    },
    get value() {
      return value;
    },
  };
}

const view = (id: string, calendar: string | null, declined = false): ExternalView => ({
  id,
  source: "google",
  title: id,
  allDay: false,
  startMs: 1,
  endMs: 2,
  startDate: "",
  endDate: "",
  free: false,
  tentative: false,
  pending: false,
  declined,
  cancelled: false,
  answer: null,
  myAnswer: null,
  location: null,
  conferenceUrl: null,
  externalUrl: null,
  calendar,
});

describe("hidden calendars", () => {
  it("keeps the choice in this browser and reads it back", () => {
    const store = fakeStore();
    writeHidden(store, new Set([calendarKey("c1", "team")]));
    expect(store.value).toBe(JSON.stringify(["c1:team"]));
    expect([...readHidden(store)]).toEqual(["c1:team"]);
  });

  it("reads a broken or foreign value as nothing hidden", () => {
    expect(readHidden(fakeStore("{oops")).size).toBe(0);
    expect(readHidden(fakeStore('{"a":1}')).size).toBe(0);
    expect([...readHidden(fakeStore('["a",3,null]'))]).toEqual(["a"]);
    expect(readHidden(null).size).toBe(0);
  });

  it("calls no API when a calendar is hidden", () => {
    const fetchSpy = vi.fn();
    vi.stubGlobal("fetch", fetchSpy);
    try {
      writeHidden(fakeStore(), new Set(["c1:team"]));
      expect(fetchSpy).not.toHaveBeenCalled();
    } finally {
      vi.unstubAllGlobals();
    }
    // The pin: neither file that owns the tick can reach the settings API.
    for (const f of ["./hiddenCalendars.ts", "../components/CalendarsTab.tsx"]) {
      const src = read(f);
      expect(src, f).not.toMatch(/fetch\(|setCalendarTick|setPushTasks|syncNow|\/api\/calendar/);
    }
    expect(read("./hiddenCalendars.ts")).toContain(HIDDEN_KEY);
  });

  it("drops the events of a hidden calendar from the grid, and keeps the others", () => {
    const all = [view("a", "c1:team"), view("b", "c1:main"), view("m", null), view("d", "c1:main", true)];
    const ids = (v: ExternalView[]) => v.map((x) => x.id);
    expect(ids(shownViews(all, false, new Set(["c1:team"])))).toEqual(["b", "m"]);
    expect(ids(shownViews(all, true, new Set(["c1:team"])))).toEqual(["b", "m", "d"]);
    // A hidden set that matches nothing changes nothing, and keeps the same list.
    const same = [view("a", "c1:team")];
    expect(shownViews(same, false, new Set(["x:y"]))).toBe(same);
  });
});
