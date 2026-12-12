"use client";

/**
 * The layout shell of a Studio app (STU-AF2b, `ai_studio.md` §5.5): the app bar, a left rail of
 * pages, and the page beside it.
 *
 * It copies the split of the CRM. The model is pure (`lib/studio/railModel.ts`). This file draws
 * the rows with `RailRow`. The frame owns the toggle and the phone drawer. A phone has no column:
 * the title opens the pages in the shell's drawer, and a row choice closes it.
 *
 * `contained` (ONE-2) keeps the phone drawer inside the frame: the app pane of the Studio IDE draws
 * the app at a phone width on a desktop page, so the shell's drawer must never open. The frame then
 * draws its own sheet of pages over its own area. As the shell's drawer does, the sheet takes the
 * focus when it opens, Escape closes it, and the focus then goes back to "Show pages".
 *
 * This file knows no page model and no view. The caller gives it the sections and the children.
 * Labels and titles come from a manifest, so they draw as text and nothing else.
 */
import { type ReactNode, useEffect, useRef, useState } from "react";

import Icon from "@/components/Icon";
import { AppTopBar, type AppTopBarBack } from "@/components/AppTopBar";
import { useMobileDrawer } from "@/components/AppShell";
import Button from "@/components/ui/Button";
import RailRow from "@/components/ui/RailRow";
import { useViewMode } from "@/components/ViewModeProvider";
import { FloorContext } from "@/lib/floorContext";
import { railClass, useRailFold } from "@/lib/railFold";
import type { RailSectionModel } from "@/lib/studio/railModel";

export interface StudioAppRail {
  sections: readonly RailSectionModel[];
  /** The id of the page on screen. */
  activePage: string;
  onPick: (page: string) => void;
  /** The ready text of a count, by page id (STU-AF3b). A page with no entry shows no count. */
  counts?: ReadonlyMap<string, string>;
}

export interface StudioAppFrameProps {
  title: string;
  back?: AppTopBarBack;
  /** App-level verbs in the app bar, next to the name. */
  actions?: ReactNode;
  /** Absent: the frame draws no rail and no toggle. */
  rail?: StudioAppRail;
  /** The scope line beside the name, such as the member of the floor view (STU-D23a). */
  subtitle?: ReactNode;
  /**
   * The floor view (STU-D23a, `lib/studio/floorView.ts`). The root takes `data-floor`, so each
   * control inside it takes its touch size (the `pointer-coarse` variant of `globals.css`).
   * The frame also gives `FloorContext` to its children (`lib/floorContext.ts`, STU-D23a-2).
   * Off, the root has no attribute and no class changes.
   */
  floor?: boolean;
  /**
   * ONE-2. The frame draws inside a part of a page, at a width of its own. On a phone layout the
   * title opens a sheet of pages inside the frame, and never the shell's drawer.
   */
  contained?: boolean;
  /**
   * Task 6001. The name of the app shows once, in the bar of the Studio IDE. With no rail (one page) and no action, the
   * frame draws no bar. With a rail or an action, the bar stays as it was.
   */
  untitled?: boolean;
  children: ReactNode;
}

/** The rows of the rail. Presentational: the frame owns where it sits. */
function RailRows({ rail, onChoose }: { rail: StudioAppRail; onChoose: (page: string) => void }) {
  return (
    <div className="flex flex-col gap-0.5">
      {rail.sections.map((section, at) => (
        <div key={`${section.title}:${at}`} role="group" aria-label={section.title || "Pages"} className="flex flex-col gap-0.5">
          {section.title ? (
            <p className="truncate px-2 pb-0.5 pt-2 text-xs font-medium text-muted-foreground">{section.title}</p>
          ) : null}
          {section.rows.map((row) => (
            <RailRow
              key={row.page}
              label={row.label}
              icon={<Icon name={row.icon} size={15} />}
              selected={row.page === rail.activePage}
              meta={rail.counts?.get(row.page)}
              onSelect={() => onChoose(row.page)}
              buttonProps={row.page === rail.activePage ? { "aria-current": "page" } : undefined}
            />
          ))}
        </div>
      ))}
    </div>
  );
}

export default function StudioAppFrame({ title, back, actions, rail, subtitle, floor = false, contained = false, untitled = false, children }: StudioAppFrameProps) {
  const { isMobile } = useViewMode();
  const { open: openDrawer, close: closeDrawer } = useMobileDrawer();
  const fold = useRailFold();
  // ONE-2: the sheet of pages of a contained frame. The shell's drawer stays shut.
  const [sheet, setSheet] = useState(false);
  const sheetNav = useRef<HTMLElement>(null);
  // The control that opened the sheet ("Show pages"). The focus goes back to it on close.
  const opener = useRef<HTMLElement | null>(null);
  const sheetShown = contained && isMobile && sheet && !!rail;

  // The open sheet takes the focus: the page on screen, or else its first control.
  useEffect(() => {
    if (!sheetShown) return;
    const nav = sheetNav.current;
    const target = nav?.querySelector<HTMLElement>('[aria-current="page"]') ?? nav?.querySelector<HTMLElement>("button");
    target?.focus();
  }, [sheetShown]);

  const closeSheet = () => {
    setSheet(false);
    const back = opener.current;
    opener.current = null;
    if (back?.isConnected) back.focus();
  };

  const choose = (page: string) => {
    rail?.onPick(page);
    if (contained) closeSheet();
    else if (isMobile) closeDrawer();
  };

  const openPages = () => {
    if (!rail) return;
    if (contained) {
      opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      setSheet(true);
      return;
    }
    openDrawer(
      <nav aria-label="Pages" className="p-2">
        <RailRows rail={rail} onChoose={choose} />
      </nav>,
    );
  };

  // A phone bar has no rail toggle. The title opens the pages instead, as the CRM title does.
  const barTitle = isMobile && rail ? (
    <span className="inline-flex max-w-full items-center gap-1 align-middle">
      <Button variant="ghost" size="icon-sm" icon="PanelLeftOpen" aria-label="Show pages" title="Show pages" onClick={openPages} />
      <span className="truncate">{title}</span>
    </span>
  ) : title;

  // The context reaches the parts that the root cannot: a dialog in its portal, and the back
  // link and the cell edit button, which have no touch size outside the floor view (STU-D23a-2).
  return (
    <FloorContext.Provider value={floor}>
    <div data-floor={floor ? "" : undefined}
      className={`flex h-full w-full flex-col overflow-hidden bg-background${contained ? " relative" : ""}`}>
      {untitled && !rail && !actions && !back && !subtitle ? null : (
        <AppTopBar
          title={barTitle}
          subtitle={subtitle}
          back={back}
          actions={actions}
          rail={rail ? { open: fold.open, onToggle: fold.toggle, noun: "the pages" } : undefined}
        />
      )}
      <div className="flex min-h-0 flex-1 overflow-hidden">
        {rail && !isMobile && fold.open ? (
          <nav aria-label="Pages" className={`w-56 shrink-0 overflow-y-auto border-r border-border bg-card p-2 ${railClass(fold.settled)}`}>
            <RailRows rail={rail} onChoose={choose} />
          </nav>
        ) : null}
        <main className="flex min-w-0 flex-1 flex-col overflow-hidden">{children}</main>
      </div>
      {sheetShown && rail ? (
        <div data-pages-sheet="" className="absolute inset-0 z-20 flex"
          onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); closeSheet(); } }}>
          <nav ref={sheetNav} aria-label="Pages" className="flex w-64 shrink-0 flex-col gap-1 overflow-y-auto border-r border-border bg-card p-2 shadow-lg">
            <div className="flex items-center justify-between gap-2 pl-2">
              <p className="text-xs font-medium text-muted-foreground">Pages</p>
              <Button variant="ghost" size="icon-sm" icon="X" aria-label="Close pages" title="Close pages" onClick={closeSheet} />
            </div>
            <RailRows rail={rail} onChoose={choose} />
          </nav>
          <div aria-hidden className="min-w-0 flex-1 bg-background/60" onClick={closeSheet} />
        </div>
      ) : null}
    </div>
    </FloorContext.Provider>
  );
}
