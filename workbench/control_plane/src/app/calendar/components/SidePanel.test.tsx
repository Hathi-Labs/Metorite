// CAL-UX-4 (task 6017): the side panel has three tabs, folds to an edge, and remembers the fold.
// The runner has no DOM, so the test reads the markup and the source.
import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("react", async (orig) => ({
  ...(await orig<typeof import("react")>()),
  useMemo: (f: () => unknown) => f(),
  useState: (v: unknown) => [v, () => undefined],
}));
vi.mock("../lib/useCalendarConnect", () => ({
  useCalendarConnections: () => ({
    data: {
      enabled: true,
      providers: { google: { available: true }, outlook: { available: true } },
      connections: [
        {
          id: "11111111-1111-4111-8111-111111111111",
          provider: "google",
          account_email: "me@example.com",
          status: "connected",
          last_sync_at: null,
          last_error: null,
          metorite_calendar: true,
          entry_count: 3,
          push_tasks: true,
          calendars: [
            { id: "main", name: "My calendar", primary: true, on: true },
            { id: "team", name: "Team", primary: false, on: true },
            { id: "off", name: "Stopped one", primary: false, on: false },
          ],
        },
      ],
    },
  }),
}));

import { CalendarsTab } from "./CalendarsTab";
import { FOLD_KEY, SidePanel, readFolded } from "./SidePanel";

const read = (f: string) => readFileSync(new URL(f, import.meta.url), "utf8");
const panel = (tabs: Array<"schedule" | "reminders" | "calendars">) =>
  renderToStaticMarkup(
    <SidePanel tabs={tabs}>
      {{ schedule: <p>S body</p>, reminders: <p>R body</p>, calendars: <p>C body</p> }}
    </SidePanel>,
  );

describe("the side panel", () => {
  it("has the three tabs, in order, ", () => {
    const html = panel(["schedule", "reminders", "calendars"]);
    const names = [...html.matchAll(/role="tab"[^>]*>(?:<[^>]+>)*([A-Za-z ]+)/g)].map((m) => m[1].trim());
    expect(names).toEqual(["To schedule", "Reminders", "Calendars"]);
    expect(html).toContain("S body");
    expect(html).not.toContain("R body");
  });

  it("has no To schedule tab in month", () => {
    const html = panel(["reminders", "calendars"]);
    expect(html).not.toContain("To schedule");
    expect(html).toContain("R body");
  });

  it("can fold, and keeps the fold in this browser", () => {
    expect(readFolded({ getItem: (k) => (k === FOLD_KEY ? "1" : null) })).toBe(true);
    expect(readFolded({ getItem: () => null })).toBe(false);
    // CAL-UX-8: with nothing remembered, a narrow window starts folded.
    expect(readFolded({ getItem: () => null }, 768)).toBe(true);
    expect(readFolded({ getItem: () => null }, 1024)).toBe(false);
    expect(readFolded({ getItem: () => "0" }, 768)).toBe(false);
    const src = read("./SidePanel.tsx");
    expect(src).toContain("localStorage.setItem(FOLD_KEY");
    // CAL-UX-8: a link opens the panel and keeps no choice.
    expect(src).toMatch(/setPicked\(openTab\);\s+showPanel\(\);/);
    expect(src).toContain("const show = () => setFolded(false);");
    expect(src).toContain('aria-label="Fold the side panel"');
    expect(src).toContain('aria-label="Open the side panel"');
  });
});

describe("the Calendars tab", () => {
  const html = renderToStaticMarkup(
    <CalendarsTab hidden={new Set(["11111111-1111-4111-8111-111111111111:team"])} onToggle={() => {}} showDeclined={false} onShowDeclined={() => {}} onOpenSettings={() => {}} />,
  );

  it("lists each account and its calendars with a tick, and leaves out a calendar that settings stopped", () => {
    expect(html).toContain("me@example.com");
    expect(html).toContain("My calendar");
    expect(html).toContain("Team");
    expect(html).not.toContain("Stopped one");
    expect(html).toContain("My tasks");
  });

  it("shows a hidden calendar unticked and a shown one ticked", () => {
    const box = (name: string) => html.match(new RegExp(`<input[^>]*aria-label="Show ${name}"[^>]*>`))?.[0] ?? "";
    expect(box("My calendar")).toMatch(/\schecked=""/);
    expect(box("Team")).not.toMatch(/\schecked=""/);
  });

  it("holds Show declined meetings and Calendar settings at the foot", () => {
    expect(html).toContain("Show declined meetings");
    expect(html.lastIndexOf("Calendar settings")).toBeGreaterThan(html.indexOf("Show declined meetings"));
  });

  it("paints the My tasks dot with the token that a task has on the grid", () => {
    expect(html).toMatch(/<span[^>]*bg-primary[^>]*><\/span><span[^>]*>My tasks/);
    expect(readFileSync(new URL("./TimeGrid.tsx", import.meta.url), "utf8")).toContain('base: { bar: "bg-primary"');
  });

  it("paints the stripe of an event on the grid with the dot of its calendar", () => {
    for (const f of ["./TimeGrid.tsx", "./ExternalAllDayRow.tsx"]) {
      expect(readFileSync(new URL(f, import.meta.url), "utf8")).toContain("categoricalAccent(");
    }
  });

  it("colours each calendar from the shared colour words, with no colour written here", () => {
    expect(html).toMatch(/bg-cat-\d+/);
    expect(read("./CalendarsTab.tsx")).not.toMatch(/#[0-9a-f]{3,8}\b|rgb\(|hsl\(/i);
  });
});
