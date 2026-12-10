/**
 * The page model of a Studio app (STU-D11a). Pure: no React, no context, no I/O.
 *
 * The one validator of a manifest is the pydantic model in `acb_common/studio_manifest.py`.
 * This reader does not validate a second way. It assumes a manifest that A2 passed. It drops
 * each part that A2 refuses, the way `parseFields` in `blocks.ts` does, and it never repairs:
 * it does not clamp a span and it does not invent a default for a bad part. The renderer
 * (STU-D11b) draws the page that `buildPage` returns.
 */

import { codePointLength } from "./codePoints";
import { LAYOUTS, MAX_BULK_ACTIONS, PRESET_REGIONS, type LayoutName, type PageDef, type ViewDef } from "./manifest";

/** The caps of A2. `pageModel.test.ts` holds them equal to the `maxItems` of the schema file. */
export const PAGE_CAPS = {
  pages: 8, tabsPerPage: 8, cellsPerList: 12, maxCols: 4,
  // STU-AF7: the header and the sections of a page.
  sectionsPerPage: 6, cellsPerSection: 6, headerText: 160, sectionTitle: 60, countLabel: 40,
} as const;

const DEFAULT_COLS = 2;
const DASHED = /^[a-z][a-z0-9_-]{0,47}$/;

export interface CellModel {
  /** The id of a view. */
  view: string;
  /** Columns the cell spans, 1 to the page `cols`. */
  span: number;
}

export interface TabModel {
  id: string;
  title: string;
  cells: CellModel[];
}

/** The header of a page (STU-AF7): one sentence and an optional count of the records of one object. */
export interface HeaderModel {
  text: string;
  count: { object: string; label: string | null } | null;
}

/** A titled group of cells that folds (STU-AF7). The id keys the folded state of a viewer. */
export interface SectionModel {
  id: string;
  title: string;
  cells: CellModel[];
}

export interface PageModel {
  id: string;
  title: string | null;
  /** `null` draws no `PageHeader` (STU-AF7). */
  header: HeaderModel | null;
  cols: number;
  /** Empty when the page has no tabs. */
  tabs: TabModel[];
  /** The cells of a page with no tabs and no sections. */
  cells: CellModel[];
  /** The sections of a page that has them (STU-AF7). Then `tabs` and `cells` are empty. */
  sections: SectionModel[];
  /** The view that opens when a record is selected, or `null`. */
  side: string | null;
  /** The preset of the page (STU-LY-0), or `null` for a page of cells and tabs. */
  layout: LayoutName | null;
  /** The view ids of each region of a preset page. Empty when `layout` is `null`. */
  regions: Record<string, string[]>;
  /** The action ids of the bulk bar of a table workspace (STU-LY-2b). Empty on every other page. */
  bulk: string[];
}

/** The manifest parts that a page reads. `actions` and `objects` serve the default pages. */
export interface PageManifest {
  views?: readonly ViewDef[] | null;
  pages?: readonly PageDef[] | null;
  actions?: readonly { id: string; uses: string }[] | null;
  objects?: readonly { name: string; label?: string | null }[] | null;
}

export interface BuiltPage {
  page: PageModel;
  /** The active tab id, or `null` when the page has no tabs. */
  tab: string | null;
  /** The cells to draw now: those of the active tab, or those of the page. */
  cells: CellModel[];
  /** Every page of the manifest, or the default pages. The first is the default pick. */
  pages: PageModel[];
}

function obj(v: unknown): Record<string, unknown> | null {
  return typeof v === "object" && v !== null && !Array.isArray(v) ? (v as Record<string, unknown>) : null;
}

function dashed(v: unknown): v is string {
  return typeof v === "string" && DASHED.test(v);
}

/** Text for a person: not blank, no control character, and within the cap. */
function plain(v: unknown, max: number): v is string {
  // Count code points, as A2 does: a character outside the BMP is one, not two.
  return typeof v === "string" && v.trim() !== "" && codePointLength(v) <= max && !/[\u0000-\u001f\u007f-\u009f]/.test(v);
}

const OBJECT_NAME = /^[a-z][a-z0-9_]{0,47}$/;

/** Read the header of a page (STU-AF7). A header that A2 refuses is dropped, and so is a bad count. */
function readHeader(v: unknown): HeaderModel | null {
  const h = obj(v);
  if (!h || !plain(h.text, PAGE_CAPS.headerText)) return null;
  const c = obj(h.count);
  const count = c && typeof c.object === "string" && OBJECT_NAME.test(c.object)
    ? { object: c.object, label: plain(c.label, PAGE_CAPS.countLabel) ? c.label : null }
    : null;
  return { text: h.text, count };
}

function readCols(v: unknown): number {
  return typeof v === "number" && Number.isInteger(v) && v >= 1 && v <= PAGE_CAPS.maxCols ? v : DEFAULT_COLS;
}

/** Read a cell list. A bad cell, a span over `cols`, an unknown view and any cell over the cap are dropped. */
function readCells(
  v: unknown, cols: number, views: ReadonlySet<string> | null, wide: ReadonlySet<string> | null = null,
): CellModel[] {
  if (!Array.isArray(v)) return [];
  const out: CellModel[] = [];
  for (const raw of v) {
    const c = obj(raw);
    if (!c || !dashed(c.view) || (views && !views.has(c.view))) continue;
    // A view of a wide block (a calendar) with no span takes the full row.
    let span = wide?.has(c.view) ? cols : 1;
    if (c.span !== undefined && c.span !== null) {
      if (typeof c.span !== "number" || !Number.isInteger(c.span) || c.span < 1 || c.span > cols) continue;
      span = c.span;
    }
    out.push({ view: c.view, span });
    if (out.length >= PAGE_CAPS.cellsPerList) break;
  }
  return out;
}

/** Read the sections (STU-AF7). A bad one, a repeated id, one with no cell and any past the cap are dropped. */
function readSections(
  v: unknown, cols: number, views: ReadonlySet<string> | null, wide: ReadonlySet<string> | null,
): SectionModel[] {
  if (!Array.isArray(v)) return [];
  const out: SectionModel[] = [];
  const seen = new Set<string>();
  for (const raw of v) {
    const x = obj(raw);
    if (!x || !dashed(x.id) || seen.has(x.id) || !plain(x.title, PAGE_CAPS.sectionTitle)) continue;
    const cells = readCells(x.cells, cols, views, wide).slice(0, PAGE_CAPS.cellsPerSection);
    if (cells.length === 0) continue;
    seen.add(x.id);
    out.push({ id: x.id, title: x.title, cells });
    if (out.length >= PAGE_CAPS.sectionsPerPage) break;
  }
  return out;
}

/**
 * Read one page. Returns `null` when the page has no usable id, or when it has more than one of
 * tabs, cells and sections, or none of them (A2 refuses each). `views`, when given, is the set of
 * declared view ids, and a cell of another view is dropped.
 */
export function readPage(
  def: unknown, views: ReadonlySet<string> | null = null, wide: ReadonlySet<string> | null = null,
): PageModel | null {
  const d = obj(def);
  if (!d || !dashed(d.id)) return null;
  const hasTabs = Array.isArray(d.tabs) && d.tabs.length > 0;
  const hasCells = Array.isArray(d.cells) && d.cells.length > 0;
  const hasSections = Array.isArray(d.sections) && d.sections.length > 0;
  if (d.layout !== undefined && d.layout !== null) return readLayoutPage(d, views);
  // A page holds tabs, cells or sections, and one only (A2 refuses the rest).
  if (Number(hasTabs) + Number(hasCells) + Number(hasSections) !== 1) return null;
  const cols = readCols(d.cols);
  const tabs: TabModel[] = [];
  if (Array.isArray(d.tabs)) {
    const seen = new Set<string>();
    for (const raw of d.tabs) {
      const t = obj(raw);
      if (!t || !dashed(t.id) || seen.has(t.id) || typeof t.title !== "string" || !t.title.trim()) continue;
      seen.add(t.id);
      tabs.push({ id: t.id, title: t.title, cells: readCells(t.cells, cols, views, wide) });
      if (tabs.length >= PAGE_CAPS.tabsPerPage) break;
    }
  }
  const side = obj(d.side);
  const sideView = side && dashed(side.view) && (!views || views.has(side.view)) ? side.view : null;
  return {
    id: d.id,
    title: typeof d.title === "string" ? d.title : null,
    header: readHeader(d.header),
    cols,
    tabs,
    cells: hasCells ? readCells(d.cells, cols, views, wide) : [],
    sections: hasSections ? readSections(d.sections, cols, views, wide) : [],
    side: sideView,
    layout: null,
    regions: {},
    bulk: [],
  };
}

const ACTION_ID = /^[a-z][a-z0-9_]{0,47}$/;

/** The action ids of `bulk` (STU-LY-2b). A bad id, a repeated id and any past the cap are dropped. */
function readBulk(v: unknown): string[] {
  if (!Array.isArray(v)) return [];
  const ids = v.filter((x): x is string => typeof x === "string" && ACTION_ID.test(x));
  return [...new Set(ids)].slice(0, MAX_BULK_ACTIONS);
}

/**
 * A page with a preset (STU-LY-0). A page with tabs, cells or a side view is not valid, and A2
 * refuses it. Each region keeps only the views that it may hold, as `readCells` does for cells.
 * It drops a region that the preset does not name and a view of another set. It never repairs.
 */
function readLayoutPage(d: Record<string, unknown>, views: ReadonlySet<string> | null): PageModel | null {
  const layout = (LAYOUTS as readonly unknown[]).includes(d.layout) ? (d.layout as LayoutName) : null;
  if (!layout) return null;
  const hasGrid = (Array.isArray(d.tabs) && d.tabs.length > 0) || (Array.isArray(d.cells) && d.cells.length > 0)
    || (Array.isArray(d.sections) && d.sections.length > 0);
  if (hasGrid || obj(d.side)) return null;
  const rules = PRESET_REGIONS[layout];
  const raw = obj(d.regions) ?? {};
  const regions: Record<string, string[]> = {};
  for (const [name, rule] of Object.entries(rules)) {
    const ids = Array.isArray(raw[name]) ? (raw[name] as unknown[]) : [];
    regions[name] = ids
      .filter((v): v is string => dashed(v) && (!views || views.has(v)))
      .slice(0, rule.cap);
  }
  return {
    id: d.id as string,
    title: typeof d.title === "string" ? d.title : null,
    // A2 allows a header on a page with a preset too (STU-AF7).
    header: readHeader(d.header),
    cols: readCols(d.cols),
    tabs: [],
    cells: [],
    sections: [],
    side: null,
    layout,
    regions,
    // A2 allows `bulk` on a table workspace only (STU-LY-2b).
    bulk: layout === "table_workspace" ? readBulk(d.bulk) : [],
  };
}

/** The view ids of the regions of a preset page, in the order of the preset table. Empty for a page with no preset. */
export function regionViews(page: Pick<PageModel, "layout" | "regions">): string[] {
  if (!page.layout) return [];
  return Object.keys(PRESET_REGIONS[page.layout]).flatMap((name) => page.regions[name] ?? []);
}

/** The page of a manifest with no `pages`: every view, one column, in order. The cell caps bind declared pages only. */
export function defaultPage(views: readonly Pick<ViewDef, "id">[] = []): PageModel {
  return {
    id: "default",
    title: null,
    header: null,
    cols: 1,
    tabs: [],
    sections: [],
    cells: views
      .filter((v) => dashed(v.id))
      .map((v) => ({ view: v.id, span: 1 })),
    side: null,
    layout: null,
    regions: {},
    bulk: [],
  };
}

const OBJECT_OF_OP = /^object:([a-z][a-z0-9_]{0,47})\./;

/**
 * The object that a view reads: its `object`, else `source.object`, else the object of the
 * action that `source.action` names. `null` when the view reads none (a markdown view).
 */
export function viewObjectName(
  view: Pick<ViewDef, "object" | "source" | "submit">,
  actions: readonly { id: string; uses: string }[] = [],
): string | null {
  if (typeof view.object === "string" && view.object) return view.object;
  if (typeof view.source?.object === "string" && view.source.object) return view.source.object;
  for (const id of [view.source?.action, view.submit]) {
    const uses = id ? actions.find((a) => a.id === id)?.uses : undefined;
    const m = uses ? OBJECT_OF_OP.exec(uses) : null;
    if (m) return m[1];
  }
  return null;
}

/**
 * The default pages of a manifest with no `pages` (`ai_studio.md` §5.5 rule 3, STU-AF1).
 * Each object gets one page with its views. A chart or a stat view goes to a `dashboard`
 * page, with each view that reads no object. The generated pages keep the caps of A2: at most
 * 8 pages and 12 cells in a page. A manifest with no object view and no chart or stat gets
 * `defaultPage(views)`, the one page of every view.
 */
export function defaultPages(manifest: {
  views?: readonly ViewDef[] | null;
  actions?: readonly { id: string; uses: string }[] | null;
  objects?: readonly { name: string; label?: string | null }[] | null;
}): PageModel[] {
  const views = (manifest.views ?? []).filter((v) => dashed(v.id));
  const byObject = new Map<string, string[]>();
  const board: string[] = [];
  let hasAggregate = false;
  for (const v of views) {
    if (v.block === "chart" || v.block === "stat") {
      hasAggregate = true;
      board.push(v.id);
      continue;
    }
    const name = viewObjectName(v, manifest.actions ?? []);
    if (name && dashed(name)) byObject.set(name, [...(byObject.get(name) ?? []), v.id]);
    else board.push(v.id);
  }
  if (byObject.size === 0 && !hasAggregate) return [defaultPage(views)];
  const cells = (ids: string[]): CellModel[] =>
    ids.slice(0, PAGE_CAPS.cellsPerList).map((view) => ({ view, span: 1 }));
  const pages: PageModel[] = [];
  for (const [name, ids] of byObject) {
    const label = manifest.objects?.find((o) => o.name === name)?.label;
    pages.push({ id: name, title: label || name, header: null, cols: 1, tabs: [], cells: cells(ids), sections: [], side: null, layout: null, regions: {}, bulk: [] });
  }
  if (board.length > 0) {
    // An object that is named "dashboard" keeps its own page, and the dashboard takes the next id.
    pages.push({ id: byObject.has("dashboard") ? "dashboard-2" : "dashboard", title: "Dashboard", header: null, cols: 2, tabs: [], cells: cells(board), sections: [], side: null, layout: null, regions: {}, bulk: [] });
  }
  return pages.slice(0, PAGE_CAPS.pages);
}

/** The tab to show: `tab` when the page declares it, else the first tab, else `null`. */
export function resolveTab(page: Pick<PageModel, "tabs">, tab: string | null | undefined): string | null {
  if (!page.tabs.length) return null;
  return page.tabs.find((t) => t.id === tab)?.id ?? page.tabs[0].id;
}

/**
 * Build the page that the renderer draws. `pageId` picks a page, and the first page of that id
 * wins (A2 refuses a repeated id, so a later one is dropped). The first page is the default pick. With no `pages` (or no readable page) the result is `defaultPage(views)`.
 */
export function buildPage(
  manifest: PageManifest,
  pageId?: string | null,
  tab?: string | null,
  codeFirst = false,
): BuiltPage {
  const views = manifest.views ?? [];
  const ids = new Set(views.map((v) => v.id));
  // A calendar takes the full row. On the code-first fact (dark by STU-LAND, review P0c of PR 4156) a code
  // screen does too: it is a whole app screen, and in half a row its frame is about 380 px wide, below the md
  // breakpoint, so its sidebar stacks (task 5554, round 2). Off the fact a code view keeps main's cell.
  const wide = new Set(views.filter((v) => v.block === "calendar" || (codeFirst && v.block === "code")).map((v) => v.id));
  const pages = (Array.isArray(manifest.pages) ? manifest.pages : [])
    .slice(0, PAGE_CAPS.pages)
    .map((p) => readPage(p, ids, wide))
    .filter((p): p is PageModel => p !== null);
  // With no readable page the manifest gets the default pages (STU-AF1).
  const all = pages.length > 0 ? pages : defaultPages({ ...manifest, views });
  const page = all.find((p) => p.id === pageId) ?? all[0];
  const active = resolveTab(page, tab);
  // A page with a preset (STU-LY-2) has no cells. Its `cells` are its region views in screen order, so the
  // parts that read the cells of a page (the New buttons, the list bar) work on it with no second path.
  const cells = page.layout
    ? regionViews(page).map((view) => ({ view, span: 1 }))
    : active === null
      // A page of sections (STU-AF7) gives its cells in the order of its sections.
      ? (page.sections.length > 0 ? page.sections.flatMap((x) => x.cells) : page.cells)
      : (page.tabs.find((t) => t.id === active)?.cells ?? []);
  return { page, tab: active, cells, pages: all };
}
