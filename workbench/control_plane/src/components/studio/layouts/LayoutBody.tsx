"use client";

/**
 * The body of a page with a preset (STU-LY-2, `project-docs/specs/studio_layouts.md` §4 and §6).
 *
 * `StudioPage` draws this in place of the cell grid when the page has a `layout`. The preset
 * decides the region, the size and the phone order, and the manifest names the views of each
 * region. This file draws no colour, no pixel size and no state: the loading, empty, error and
 * no-permission states come from `StudioBlockState` through the caller of `renderView`, and the
 * fence of `StudioBlockState.test.ts` refuses a local copy in this folder.
 *
 * Built: `table_workspace` (LY-2) and `board` (LY-4), which draw the one view of their `main` region, and
 * `dashboard` (LY-7): the `kpis` in a grid (2 columns on a phone and a tablet, 4 in a page of 56rem or more), the `charts` in a grid
 * (one column on a phone, 2 on a wide screen) and the `worklist` table. The other presets name a block or a
 * bar that a later slice builds, and each one says so in a plain sentence until then. `work_queue` and
 * `approval_queue` (LY-6) draw the `list` and the `detail` side by side when the page is wide (35 and 65 percent),
 * and one under the other below that. The decision bar of an approval queue is a later part of LY-6 (task 3319).
 */

import type { ReactNode } from "react";

import ScrollCue from "@/components/studio/layouts/ScrollCue";
import type { LayoutName } from "@/lib/studio/manifest";

export interface LayoutBodyProps {
  layout: LayoutName;
  regions: Record<string, string[]>;
  renderView: (id: string) => ReactNode;
  /** The title of a view, for the label of its region. */
  titleOf: (id: string) => string;
  /** A control row above the table of a table workspace, such as the Columns menu (STU-LY-2b). */
  tableHeader?: ReactNode;
  /** A control row above the stats of a dashboard, such as the period (STU-LY-7b). */
  layoutHeader?: ReactNode;
  /** The first line of App Home (LOOK-1). The other presets ignore it. */
  greeting?: ReactNode;
}

/** The presets that this file draws. A later slice adds one. */
export const DRAWN_LAYOUTS: readonly LayoutName[] = ["table_workspace", "board", "dashboard", "work_queue", "approval_queue", "app_home"];

export default function LayoutBody({ layout, regions, renderView, titleOf, tableHeader, layoutHeader, greeting }: LayoutBodyProps) {
  if (!DRAWN_LAYOUTS.includes(layout)) {
    return <p data-layout-pending={layout} className="text-sm text-muted-foreground">This layout is not drawn yet.</p>;
  }
  if (layout === "app_home") return <AppHome regions={regions} renderView={renderView} titleOf={titleOf} greeting={greeting} />;
  if (layout === "dashboard") return <Dashboard regions={regions} renderView={renderView} titleOf={titleOf} header={layoutHeader} />;
  if (layout === "work_queue" || layout === "approval_queue") {
    return <Queue layout={layout} regions={regions} renderView={renderView} titleOf={titleOf} />;
  }
  const main = regions.main?.[0];
  const node = main ? renderView(main) : null;
  return (
    <div data-layout={layout} className="flex min-w-0 flex-col gap-3">
      {main && node ? (
        <section aria-label={titleOf(main)} className="min-w-0">
          {layout === "table_workspace" && tableHeader ? <div className="mb-2">{tableHeader}</div> : null}
          {layout === "table_workspace" ? (
            // With the record panel open the page is narrow. The table keeps a readable width and scrolls
            // inside its own strip, so no column shrinks to one character (capture finding, task 3315).
            <div data-table-strip className="overflow-x-auto"><div className="min-w-[40rem]">{node}</div></div>
          ) : layout === "board" ? <ScrollCue>{node}</ScrollCue> : node}
        </section>
      ) : (
        <p className="text-sm text-muted-foreground">{`This page has no ${layout === "board" ? "board" : "table"} to show.`}</p>
      )}
    </div>
  );
}

/**
 * The dashboard (L4). The most important tile is first in `kpis`, so it sits top-left. Each tile is its own
 * labelled region, and the caller of `renderView` gives each one its own loading and error state, so one
 * failed tile never blanks the page.
 */
function Dashboard({ regions, renderView, titleOf, header }: Pick<LayoutBodyProps, "regions" | "renderView" | "titleOf"> & { header?: ReactNode }) {
  const tile = (id: string) => {
    const node = renderView(id);
    // A stat with a long value takes two columns, so its number stays large enough to read (`StudioStat`).
    return node ? <section key={id} aria-label={titleOf(id)} className="min-w-0 has-[[data-stat-wide]]:col-span-2">{node}</section> : null;
  };
  const kpis = (regions.kpis ?? []).map(tile);
  const charts = (regions.charts ?? []).map(tile);
  const work = (regions.worklist ?? []).map(tile);
  if (kpis.every((x) => x === null)) {
    return <p className="text-sm text-muted-foreground">This page has no stat to show.</p>;
  }
  return (
    <div data-layout="dashboard" className="@container flex min-w-0 flex-col gap-3 sm:gap-4">
      {header ?? null}
      {/* The width of the page decides, not of the window: the shell rail and the app rail take room (DESIGN_SYSTEM §6). */}
      <div data-dashboard-kpis className="grid grid-flow-row-dense grid-cols-2 gap-3 sm:gap-4 @4xl:grid-cols-4">{kpis}</div>
      {charts.length > 0 ? <div data-dashboard-charts className="grid grid-cols-1 gap-3 sm:gap-4 lg:grid-cols-2">{charts}</div> : null}
      {work.length > 0 ? <div data-dashboard-worklist>{work}</div> : null}
    </div>
  );
}

/**
 * The queue (L7, L8): the list of the items beside the open item. The list comes first in reading order, so
 * the Tab order and a phone both go list, then item. The width of the page decides, not of the window, because
 * the shell rail and a record panel take room (DESIGN_SYSTEM §6).
 */
function Queue({ layout, regions, renderView, titleOf }: Pick<LayoutBodyProps, "layout" | "regions" | "renderView" | "titleOf">) {
  // "Back to the list" of the item finds the list by `data-queue-region`, and the list takes the focus.
  const pane = (id: string | undefined, region: "list" | "item") => {
    const node = id ? renderView(id) : null;
    return id && node ? (
      <section aria-label={titleOf(id)} data-queue-region={region} tabIndex={region === "list" ? -1 : undefined}
        className="min-w-0 rounded-sm outline-none focus-visible:ring-2 focus-visible:ring-ring">{node}</section>
    ) : null;
  };
  const list = pane(regions.list?.[0], "list");
  const detail = pane(regions.detail?.[0], "item");
  if (!list) return <p className="text-sm text-muted-foreground">This page has no list to show.</p>;
  return (
    <div className="@container min-w-0">
      <div data-layout={layout} className="grid min-w-0 grid-cols-1 gap-3 sm:gap-4 @4xl:grid-cols-[minmax(0,35fr)_minmax(0,65fr)]">
        {list}
        {detail}
      </div>
    </div>
  );
}

/**
 * App Home (LOOK-1, `studio_layouts.md` section 11). A greeting, up to 4 numbers, the work that needs the member,
 * and what changed lately. No region is required: a Home with a greeting alone is valid. Each part is its own
 * labelled region, so one failed view never blanks the page.
 */
function AppHome({ regions, renderView, titleOf, greeting }: Pick<LayoutBodyProps, "regions" | "renderView" | "titleOf" | "greeting">) {
  const part = (id: string) => {
    const node = renderView(id);
    return node ? <section key={id} aria-label={titleOf(id)} className="min-w-0">{node}</section> : null;
  };
  // A number with a long value takes two columns, so it stays large enough to read (`StudioStat`), as on a dashboard.
  const tile = (id: string) => {
    const node = renderView(id);
    return node ? <section key={id} aria-label={titleOf(id)} className="min-w-0 has-[[data-stat-wide]]:col-span-2">{node}</section> : null;
  };
  const kpis = (regions.kpis ?? []).map(tile);
  const work = (regions.worklist ?? []).map((id) => [id, part(id)] as const).filter(([, n]) => n !== null);
  const recent = (regions.recent ?? []).map((id) => [id, part(id)] as const).filter(([, n]) => n !== null);
  // A Home with no part asks the member for the next step, so the page is never blank (spec section 11.3).
  const empty = kpis.every((x) => x === null) && work.length === 0 && recent.length === 0;
  return (
    <div data-layout="app_home" className="@container flex min-w-0 flex-col gap-4 sm:gap-5">
      {greeting ? <p data-home-greeting className="text-lg font-semibold text-foreground sm:text-xl">{greeting}</p> : null}
      {empty ? (
        <p data-home-empty className="text-sm text-muted-foreground">
          This home page has nothing to show yet. Add a number or a list to it.
        </p>
      ) : null}
      {kpis.some((x) => x !== null) ? (
        // The width of the page decides, not of the window: the shell rail and the app rail take room (DESIGN_SYSTEM §6).
        <div data-home-kpis className="grid grid-flow-row-dense grid-cols-2 gap-3 sm:gap-4 @3xl:grid-cols-4">{kpis}</div>
      ) : null}
      {work.map(([id, node]) => (
        <div key={id} data-home-worklist className="flex min-w-0 flex-col gap-2">
          <h2 className="text-sm font-semibold text-foreground">Needs you</h2>
          {node}
        </div>
      ))}
      {recent.map(([id, node]) => (
        <div key={id} data-home-recent className="flex min-w-0 flex-col gap-2">
          <h2 className="text-sm font-semibold text-foreground">Recent</h2>
          {node}
        </div>
      ))}
    </div>
  );
}
