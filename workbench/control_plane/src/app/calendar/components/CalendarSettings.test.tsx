// CAL-UX-1 (task 6014): Calendar settings is one window with four tabs.
// The runner has no DOM. The tab bodies are plain function components, so the test expands them
// into their controls and drives each control's handler. Fence for the window and its tabs.
import { readFileSync } from "node:fs";
import { isValidElement, type ReactElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("react", async (orig) => ({
  ...(await orig<typeof import("react")>()),
  useMemo: (f: () => unknown) => f(),
  useState: (v: unknown) => [v, () => undefined],
}));

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { Input, Textarea } from "@/components/ui/Input";
import SelectButton from "@/components/ui/SelectButton";
import Switch from "@/components/ui/Switch";
import type { TaskSettings } from "@/app/tasks/lib/api";

import { SETTINGS_TABS } from "./CalendarSettings";
import { FocusTab, PlannerTab, WorkingHoursTab } from "./CalendarSettingsTabs";

const read = (f: string) => readFileSync(new URL(f, import.meta.url), "utf8");

const SETTINGS = {
  timezone: "Asia/Kolkata",
  dayStartHour: 9,
  dayEndHour: 18,
  dailyCapacityMins: 360,
  bufferMins: 10,
  maxFocusRunMins: 90,
  breakMins: 10,
  lunchStartHour: 13,
  lunchEndHour: 14,
  autoRollover: false,
  planningPrompt: "",
  energyWindows: [{ start_hour: 9, end_hour: 12, energy: "high" }],
  dayTemplates: [
    { days: [1], start_hour: 17, end_hour: 18, kind: "block", label: "Gym", theme: "" },
    { days: [], start_hour: 14, end_hour: 16, kind: "focus", label: "Deep", theme: "writing" },
  ],
} as unknown as TaskSettings;

const LEAF = new Set<unknown>([Switch, Input, Textarea, SelectButton, Button, Icon]);

/** Expand function components until only the controls and host nodes are left. */
function controls(node: ReactNode, out: ReactElement<Record<string, unknown>>[] = []) {
  if (Array.isArray(node)) {
    node.forEach((n) => controls(n, out));
  } else if (isValidElement(node)) {
    const el = node as ReactElement<Record<string, unknown>>;
    if (typeof el.type === "function" && !LEAF.has(el.type)) {
      controls((el.type as (p: unknown) => ReactNode)(el.props), out);
    } else {
      if (LEAF.has(el.type)) out.push(el);
      controls(el.props.children as ReactNode, out);
    }
  }
  return out;
}

function drive(tab: (p: { settings: TaskSettings; onChange: (p: Partial<TaskSettings>) => void }) => ReactNode) {
  const patches: Partial<TaskSettings>[] = [];
  const all = controls(tab({ settings: SETTINGS, onChange: (p) => patches.push(p) }));
  const name = (el: ReactElement<Record<string, unknown>>) => String(el.props.label ?? el.props["aria-label"] ?? el.props.id ?? "");
  const find = (n: string) => {
    const el = all.find((e) => name(e) === n);
    if (!el) throw new Error(`no control named "${n}"`);
    return el.props as Record<string, (v: unknown) => void>;
  };
  const type = (n: string, value: string) => find(n).onChange({ target: { value } });
  const last = () => patches[patches.length - 1];
  return { all, patches, find, type, last, name };
}

describe("the window", () => {
  it("has the four tabs, in order, with Calendars first", () => {
    expect(SETTINGS_TABS.map((t) => t.label)).toEqual(["Calendars", "Working hours", "Focus and breaks", "AI planner"]);
  });

  const src = read("./CalendarSettings.tsx");
  it("is one Modal with the shared RailTabs, a SaveMark, and opens on Calendars", () => {
    expect(src).toContain('import Modal from "@/components/ui/Modal"');
    expect(src).toContain('import RailTabs from "@/components/RailTabs"');
    // The window takes the focus, not a tab and not the X, so no ring shows at open.
    expect(src).toContain('closest<HTMLElement>(\'[role="dialog"]\')');
    expect(src).toContain('import SaveMark from "@/components/ui/SaveMark"');
    expect(src).toContain('useState<SettingsTabId>("calendars")');
  });

  it("is mounted only while open, so a connect return (?settings=1, ?calendar_connected=) lands on Calendars", () => {
    const view = read("../CalendarView.tsx");
    expect(view).toContain("{settingsOpen && (");
    expect(view).toContain("<CalendarSettings");
    expect(view).toContain("onOpenSettings={openConnectSettings}");
  });

  it("hides the Calendars tab while the connect feature is off, and opens Working hours", () => {
    expect(src).toContain("hideCalendars");
    expect(src).toContain('hideCalendars && picked === "calendars" ? "hours"');
  });

  it("writes through the one onChange and no other store", () => {
    expect(src).toContain("useSettingsSave(onChange, settings)");
    expect(src).toContain("send.current(p)");
    expect(src).not.toContain("fetch(");
  });

  it("draws no text under 12 px in the window files", () => {
    for (const f of ["./CalendarSettings.tsx", "./CalendarSettingsTabs.tsx", "./CalendarConnections.tsx", "./AlsoSyncCalendar.tsx"]) {
      expect(read(f), f).not.toMatch(/text-\[(?:[0-9]|1[01])px\]/);
    }
  });

  it("drops the Lunch quick-preset note and keeps one line of help for a setting", () => {
    expect(read("./CalendarSettingsTabs.tsx")).not.toContain("Lunch is the quick preset");
  });
});

describe("every setting of today still saves, with the same key", () => {
  it("Working hours: time zone, hours, lunch", () => {
    const d = drive(WorkingHoursTab);
    d.find("Time zone").onChange("Europe/London");
    expect(d.last()).toEqual({ timezone: "Europe/London" });
    d.find("Working hours, from").onChange(8);
    expect(d.last()).toEqual({ dayStartHour: 8 });
    d.find("Working hours, to").onChange(20);
    expect(d.last()).toEqual({ dayEndHour: 20 });
    d.find("Lunch, from").onChange(12);
    expect(d.last()).toEqual({ lunchStartHour: 12 });
    d.find("Lunch, to").onChange(13);
    expect(d.last()).toEqual({ lunchEndHour: 13 });
    d.find("Protect a lunch break").onChange(false);
    expect(d.last()).toEqual({ lunchStartHour: 0, lunchEndHour: 0 });
    d.find("Protect a lunch break").onChange(true);
    expect(d.last()).toEqual({ lunchStartHour: 13, lunchEndHour: 14 });
  });

  it("Working hours: blocked time is the windows of kind block, and only those", () => {
    const d = drive(WorkingHoursTab);
    expect(d.all.filter((e) => d.name(e) === "Name")).toHaveLength(1);
    d.type("Name", "Run");
    const dt = (d.last().dayTemplates ?? []) as { label: string; kind: string }[];
    expect(dt.map((t) => [t.kind, t.label])).toEqual([["block", "Run"], ["focus", "Deep"]]);
  });

  it("Focus and breaks: capacity, breaks, gap, energy windows", () => {
    const d = drive(FocusTab);
    d.type("Focus hours each day", "5");
    expect(d.last()).toEqual({ dailyCapacityMins: 300 });
    d.type("Break after focus", "60");
    expect(d.last()).toEqual({ maxFocusRunMins: 60 });
    d.type("Break length", "15");
    expect(d.last()).toEqual({ breakMins: 15 });
    d.type("Gap between tasks", "5");
    expect(d.last()).toEqual({ bufferMins: 5 });
    d.find("Energy").onChange("low");
    expect(d.last()).toEqual({ energyWindows: [{ start_hour: 9, end_hour: 12, energy: "low" }] });
    d.find("Energy window, from").onChange(8);
    expect(d.last().energyWindows?.[0].start_hour).toBe(8);
  });

  it("Focus and breaks: focus windows are the windows of kind focus, with a kind of work", () => {
    const d = drive(FocusTab);
    d.type("Kind of work", "calls");
    const dt = (d.last().dayTemplates ?? []) as { theme: string; kind: string }[];
    expect(dt.map((t) => [t.kind, t.theme])).toEqual([["block", ""], ["focus", "calls"]]);
  });

  it("AI planner: the standing instruction and the morning return", () => {
    const d = drive(PlannerTab);
    d.type("cal-planning-prompt", "Deep work first");
    expect(d.last()).toEqual({ planningPrompt: "Deep work first" });
    d.find("Return unfinished tasks to my list each morning").onChange(true);
    expect(d.last()).toEqual({ autoRollover: true });
  });

  it("the tabs write no key that the old drop-down did not write", () => {
    const keys = new Set<string>();
    for (const tab of [WorkingHoursTab, FocusTab, PlannerTab]) {
      const d = drive(tab);
      for (const e of d.all) {
        const p = e.props as Record<string, (v: unknown) => void>;
        if (typeof p.onChange !== "function") continue;
        for (const v of [1, "high", true, { target: { value: "4" } }]) {
          try {
            d.patches.length = 0;
            p.onChange(v);
            Object.keys(d.patches[0] ?? {}).forEach((k) => keys.add(k));
          } catch {
            /* a control that wants another value */
          }
        }
      }
    }
    const old = new Set([
      "timezone", "dayStartHour", "dayEndHour", "dailyCapacityMins", "bufferMins", "maxFocusRunMins", "breakMins",
      "lunchStartHour", "lunchEndHour", "autoRollover", "planningPrompt", "energyWindows", "dayTemplates",
    ]);
    for (const k of keys) expect(old.has(k), k).toBe(true);
    expect(keys.size).toBeGreaterThanOrEqual(10);
  });

  it("each tab draws", () => {
    for (const tab of [WorkingHoursTab, FocusTab, PlannerTab]) {
      const html = renderToStaticMarkup(tab({ settings: SETTINGS, onChange: () => undefined }) as ReactElement);
      expect(html.length).toBeGreaterThan(200);
    }
  });
});

describe("the words of the Focus and breaks tab", () => {
  it("uses the plain headings, and draws no None yet line for an empty list", async () => {
    const { renderToStaticMarkup } = await import("react-dom/server");
    const { createElement } = await import("react");
    const html = renderToStaticMarkup(
      createElement(FocusTab, { settings: { energyWindows: [], dayTemplates: [] } as never, onChange: () => undefined }),
    );
    for (const w of ["When you are sharp", "The planner puts hard work here.", "Time kept for one kind of work", "Calls, deep work or meetings.", "Gap between tasks"])
      expect(html).toContain(w);
    for (const w of ["Energy windows", "Focus windows", "Gap between blocks", "None yet"]) expect(html).not.toContain(w);
  });
});
