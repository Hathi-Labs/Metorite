"use client";

/**
 * Calendar settings: one window with four tabs (CAL-UX-1, task 6014).
 *
 * Calendars, Working hours, Focus and breaks, AI planner. It replaces the 320 px drop-down. A
 * centred `Modal` (focus returns to the gear, Escape, the X and an outside press close it), and
 * `Tabs` in a column on the left. On a phone the tabs are one row that scrolls sideways.
 *
 * Every change saves as before, through the one `onChange` patch, and a "Saved" mark shows. No
 * setting key and no API changed. The chat tool of task 1676 writes the same keys.
 *
 * Fence: `CalendarSettings.test.tsx`.
 */

import { useEffect, useRef, useState } from "react";

import Modal from "@/components/ui/Modal";
import SaveMark from "@/components/ui/SaveMark";
import RailTabs from "@/components/RailTabs";
import type { TabDef } from "@/components/Tabs";
import type { TaskSettings } from "@/app/tasks/lib/api";

import { isEnabled, type ReturnNotice } from "../lib/calendarConnections";
import { createSettingsSave, NOT_SAVED_WORDS, type SaveState } from "../lib/settingsSave";
import { useCalendarConnections } from "../lib/useCalendarConnect";
import { ConnectedCalendarsSection } from "./CalendarConnections";
import { FocusTab, PlannerTab, WorkingHoursTab } from "./CalendarSettingsTabs";

export type SettingsTabId = "calendars" | "hours" | "focus" | "planner";

/** The four tabs, in order. The first one opens first, and the return from a connect opens it too. */
export const SETTINGS_TABS: readonly TabDef[] = [
  { id: "calendars", label: "Calendars", icon: "Calendar" },
  { id: "hours", label: "Working hours", icon: "Clock" },
  { id: "focus", label: "Focus and breaks", icon: "Timer" },
  { id: "planner", label: "AI planner", icon: "Sparkles" },
];

const PANEL_ID = "cal-settings-panel";

/** The mark of the window, from the tracker of `lib/settingsSave.ts`. */
function useSettingsSave(
  onChange: (patch: Partial<TaskSettings>) => Promise<void> | void,
  settings: TaskSettings,
) {
  const [state, setState] = useState<SaveState>({ running: 0, failed: new Set(), saved: false });
  const [pending, setPending] = useState(false);
  const [fresh, setFresh] = useState(false);
  const send = useRef(onChange);
  const shown = useRef(settings);
  useEffect(() => {
    send.current = onChange;
    shown.current = settings;
  });
  const [tracker] = useState(() => createSettingsSave<TaskSettings>((p) => send.current(p), setState));
  const busy = state.running > 0;
  // "Saving…" shows only for a write that takes longer than 300 ms, and "Saved" fades after 1.5 s.
  useEffect(() => {
    if (!busy) return;
    const t = setTimeout(() => setPending(true), 300);
    return () => {
      clearTimeout(t);
      setPending(false);
    };
  }, [busy]);
  const done = !busy && state.saved && state.failed.size === 0;
  useEffect(() => {
    /* eslint-disable react-hooks/set-state-in-effect -- the words show, then fade */
    if (!done) return;
    setFresh(true);
    const t = setTimeout(() => setFresh(false), 1500);
    return () => {
      clearTimeout(t);
      setFresh(false);
    };
    /* eslint-enable react-hooks/set-state-in-effect */
  }, [done]);
  const failed = !busy && state.failed.size > 0;
  return {
    change: (patch: Partial<TaskSettings>) => void tracker.change(patch),
    mark: {
      phase: busy ? ("running" as const) : failed ? ("failed" as const) : fresh ? ("done" as const) : ("idle" as const),
      pending,
      error: failed ? NOT_SAVED_WORDS : null,
      saved: done,
      canUndo: false,
      retry: () => void tracker.retry(shown.current),
    },
  };
}

export function CalendarSettings({
  settings,
  onChange,
  onClose,
  connectNotice = null,
  onDismissConnectNotice = () => {},
  guideOpen = false,
}: {
  settings: TaskSettings;
  onChange: (patch: Partial<TaskSettings>) => Promise<void> | void;
  onClose: () => void;
  /** What the consent redirect said (CE-10c). Drawn once, in the card of that account. */
  connectNotice?: ReturnNotice | null;
  onDismissConnectNotice?: () => void;
  /** Open the How to connect guide expanded. */
  guideOpen?: boolean;
}) {
  const [picked, setTab] = useState<SettingsTabId>("calendars");
  // The calendar connect feature ships dark: a 404 gives null, and then the Calendars tab would be empty.
  const conns = useCalendarConnections().data;
  const hideCalendars = conns === null || (conns !== undefined && !isEnabled(conns));
  const tabs = hideCalendars ? SETTINGS_TABS.filter((t) => t.id !== "calendars") : [...SETTINGS_TABS];
  const tab: SettingsTabId = hideCalendars && picked === "calendars" ? "hours" : picked;
  const save = useSettingsSave(onChange, settings);
  const change = save.change;

  return (
    <Modal
      open
      onClose={onClose}
      title="Calendar settings"
      icon="Settings2"
      size="4xl"
      closeLabel="Close calendar settings"
      headerEnd={<SaveMark action={save.mark} className="w-24 sm:w-48" />}
      // The window takes the focus, with no ring (it has outline-none). The first Tab key press then reaches
      // the selected tab, with the normal ring. A ring on the X or on a tab at open reads like an alarm.
      initialFocus={() =>
        document.querySelector<HTMLElement>('nav[aria-label="Calendar settings"]')?.closest<HTMLElement>('[role="dialog"]') ?? true
      }
      // 600 px on a PC, the same on each tab, so a change of tab moves nothing.
      className="sm:h-[min(600px,calc(100dvh-2rem))] max-sm:h-[calc(100dvh-var(--phone-nav-h,0px)-2rem)] max-sm:max-h-[calc(100dvh-var(--phone-nav-h,0px)-2rem)]"
    >
      <div className="flex min-h-0 flex-1 flex-col sm:flex-row">
        <nav aria-label="Calendar settings" className="shrink-0 border-b border-border px-2 pt-1 sm:w-56 sm:border-b-0 sm:border-r sm:p-2">
          <RailTabs
            tabs={tabs}
            activeTab={tab}
            onTabChange={(id) => setTab(id as SettingsTabId)}
            panelId={PANEL_ID}
          />
        </nav>
        <div className="flex min-h-0 min-w-0 flex-1 flex-col">
          <div
            id={PANEL_ID}
            role="tabpanel"
            aria-labelledby={`${PANEL_ID}-tab-${tab}`}
            className="min-h-0 flex-1 overflow-y-auto px-4 py-3 sm:px-6"
          >
            {tab === "calendars" && (
              <ConnectedCalendarsSection
                notice={connectNotice}
                onDismissNotice={onDismissConnectNotice}
                guideOpen={guideOpen}
              />
            )}
            {tab === "hours" && <WorkingHoursTab settings={settings} onChange={change} />}
            {tab === "focus" && <FocusTab settings={settings} onChange={change} />}
            {tab === "planner" && <PlannerTab settings={settings} onChange={change} />}
          </div>
        </div>
      </div>
    </Modal>
  );
}
