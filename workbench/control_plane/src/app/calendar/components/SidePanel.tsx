"use client";

/**
 * The one side panel of the Calendar (CAL-UX-4): three tabs, To schedule,
 * Reminders and Calendars. It folds to a thin edge, and this browser remembers
 * the fold. With nothing remembered, a window under 1024 px starts folded, so
 * the grid keeps its width on a tablet (CAL-UX-8). Month has no time to place a task in, so it has no To schedule tab.
 * The panel holds no data. The page hands it the three bodies.
 *
 * Fence: `SidePanel.test.tsx`.
 */
import { useEffect, useState, type ReactNode } from "react";

import Icon from "@/components/Icon";
import Tabs, { type TabDef } from "@/components/Tabs";

export type SideTab = "schedule" | "reminders" | "calendars";
export const FOLD_KEY = "calendar:side-folded";

/** Under this width the panel leaves too little room for the grid. */
export const FOLD_BELOW_PX = 1024;

export function readFolded(storage: Pick<Storage, "getItem"> | null, width = FOLD_BELOW_PX): boolean {
  let kept: string | null | undefined;
  try {
    kept = storage?.getItem(FOLD_KEY);
  } catch {
    /* a blocked storage remembers nothing */
  }
  // A choice of the member wins over the width.
  return kept === "1" || (kept !== "0" && width < FOLD_BELOW_PX);
}

function useFolded(): [boolean, (v: boolean) => void, () => void] {
  const [folded, setFolded] = useState(false);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- localStorage is client-only
    setFolded(readFolded(window.localStorage, window.innerWidth));
  }, []);
  const set = (v: boolean) => {
    setFolded(v);
    try {
      window.localStorage.setItem(FOLD_KEY, v ? "1" : "0");
    } catch {
      /* the fold lasts until the page closes */
    }
  };
  // A link opens the panel for this visit. It is not a choice of the member, so nothing is kept.
  const show = () => setFolded(false);
  return [folded, set, show];
}

const PANEL_ID = "calendar-side-panel";
const ICONS: Record<SideTab, string> = { schedule: "CalendarPlus", reminders: "Bell", calendars: "CalendarDays" };
const LABELS: Record<SideTab, string> = { schedule: "To schedule", reminders: "Reminders", calendars: "Calendars" };

export function SidePanel({
  tabs,
  openTab = null,
  askKey = 0,
  children,
}: {
  /** A tab to open now, such as Reminders for a link to one reminder. */
  openTab?: SideTab | null;
  /** A new number asks for `openTab` again, though it is the same tab. */
  askKey?: number;
  /** The tabs to draw, in order. */
  tabs: SideTab[];
  children: Partial<Record<SideTab, ReactNode>>;
}) {
  const [folded, setFolded, showPanel] = useFolded();
  const [picked, setPicked] = useState<SideTab>("schedule");
  useEffect(() => {
    /* eslint-disable react-hooks/set-state-in-effect -- a link asks for a tab */
    if (!openTab) return;
    setPicked(openTab);
    showPanel();
    /* eslint-enable react-hooks/set-state-in-effect */
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `showPanel` is rebuilt each render
  }, [openTab, askKey]);
  const tab = tabs.includes(picked) ? picked : tabs[0];
  const defs: TabDef[] = tabs.map((id) => ({
    id,
    label: LABELS[id],
  }));

  if (folded) {
    return (
      <aside aria-label="Side panel" className="hidden w-9 shrink-0 flex-col items-center gap-1 border-l border-border bg-card py-2 md:flex">
        <button
          type="button"
          aria-label="Open the side panel"
          title="Open the side panel"
          onClick={() => setFolded(false)}
          className="tech-transition rounded-md p-1.5 text-muted-foreground hover:bg-secondary hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring"
        >
          <Icon name="ChevronsLeft" className="h-4 w-4" />
        </button>
        {tabs.map((id) => (
          <button
            key={id}
            type="button"
            aria-label={LABELS[id]}
            title={LABELS[id]}
            onClick={() => {
              setPicked(id);
              setFolded(false);
            }}
            className="tech-transition rounded-md p-1.5 text-muted-foreground hover:bg-secondary hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring"
          >
            <Icon name={ICONS[id]} className="h-4 w-4" />
          </button>
        ))}
      </aside>
    );
  }

  return (
    <aside aria-label="Side panel" className="hidden min-h-0 w-80 shrink-0 flex-col border-l border-border bg-card md:flex">
      <div className="flex shrink-0 items-start border-b border-border pr-1.5">
        <div className="min-w-0 flex-1">
          <Tabs tabs={defs} activeTab={tab} onTabChange={(id) => setPicked(id as SideTab)} variant="underline" chrome="inline" dense panelId={PANEL_ID} />
        </div>
        <button
          type="button"
          aria-label="Fold the side panel"
          title="Fold the side panel"
          onClick={() => setFolded(true)}
          className="tech-transition mt-1.5 shrink-0 rounded-md p-1.5 text-muted-foreground hover:bg-secondary hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring"
        >
          <Icon name="ChevronsRight" className="h-4 w-4" />
        </button>
      </div>
      <div id={PANEL_ID} role="tabpanel" aria-labelledby={`${PANEL_ID}-tab-${tab}`} className="flex min-h-0 flex-1 flex-col">
        {children[tab]}
      </div>
    </aside>
  );
}
