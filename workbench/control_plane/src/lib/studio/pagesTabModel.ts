/**
 * The model of the Pages tab of the Studio IDE (`ai_studio.md` §5.5, slice AF-8b-2).
 *
 * The tab draws the pages and the rail of the draft. This file holds the reads and the one act
 * rule, as pure functions, so a test can run them with no DOM. An edit is NEVER written here. Each
 * act calls a function of `frameEdit.ts`, and `applyFrame` sends the result only when it differs.
 */
import { codePointLength } from "./codePoints";
import { countCanShow } from "./draftProblems";
import { colsFloor, put } from "./frameEdit";
import { LAYOUTS, MAX_NAV_ROWS, MAX_NAV_SECTIONS, PRESET_REGIONS, type LayoutName, type StudioManifest } from "./manifest";
import { hasSections, PRESET_LABELS, regionChoices } from "./layoutEdit";
import { cellCapRoom, type Loc } from "./pageLayout";
import { defaultPages, PAGE_CAPS, readPage, type PageModel } from "./pageModel";
import { removeCellWhy, removeTabWhy } from "./tabEdit";
import { DEFAULT_RAIL_ICON, railFor, type RailSectionModel } from "./railModel";

type Obj = Record<string, unknown>;
const isObj = (v: unknown): v is Obj => typeof v === "object" && v !== null && !Array.isArray(v);
const list = (v: unknown): Obj[] => (Array.isArray(v) ? v.filter(isObj) : []);
const str = (v: unknown): string => (typeof v === "string" ? v : "");

/** The words under the tab title. The IDE Preview does not draw the frame, so the line says where to look. */
export const PAGES_TAB_LINE = "The pages and the rail of your app. Save, then open the app to see them.";
export const MATERIALIZE_NOTE = "Once you edit, a new view no longer joins a page by itself.";
export const COLS_HINT = "A cell is wider than that";
export const CAP_NOTE = `An app holds at most ${PAGE_CAPS.pages} pages.`;

/**
 * Send `fn(manifest)` to the page when it changed the manifest. A bad request gives back the same
 * object, and then nothing is sent. Returns true when a change was sent.
 */
export function applyFrame(
  manifest: unknown,
  onChange: (next: unknown) => void,
  fn: (m: unknown) => unknown,
): boolean {
  const next = fn(manifest);
  if (next === manifest) return false;
  onChange(next);
  return true;
}

export interface PageRow {
  id: string;
  /** The title, or "" when the page has none. */
  title: string;
  cols: number;
  /** The least columns that the cells allow. */
  floor: number;
  /** Why the Columns picker is off, or null. */
  colsWhy: string | null;
  /** One line for each tab or cell, as read-only text. */
  parts: string[];
}

export interface PagesView {
  /** False when the manifest declares no page, and so the rows are the built-in pages. */
  declared: boolean;
  pages: PageRow[];
  full: boolean;
}

function partsOf(page: PageModel): string[] {
  if (page.layout) {
    return Object.entries(page.regions).filter(([, ids]) => ids.length > 0).map(([name, ids]) => `${name}: ${ids.join(", ")}`);
  }
  if (page.tabs.length > 0) {
    return page.tabs.map((t) => `${t.title}: ${t.cells.map((c) => c.view).join(", ") || "no cell"}`);
  }
  if (page.sections.length > 0) {
    return page.sections.map((x) => `${x.title}: ${x.cells.map((c) => c.view).join(", ")}`);
  }
  return page.cells.map((c) => (c.span > 1 ? `${c.view} (spans ${c.span})` : c.view));
}

function rowOf(page: PageModel, raw: unknown): PageRow {
  const colsWhy = isObj(raw) && hasSections(raw) ? SECTIONS_COLS_NOTE : null;
  return { id: page.id, title: page.title ?? "", cols: page.cols, floor: colsFloor(raw), colsWhy, parts: partsOf(page) };
}

/** The pages to draw. A manifest with no `pages` gets the built-in pages, which the tab shows read-only. */
export function pagesView(manifest: unknown): PagesView {
  const m = isObj(manifest) ? manifest : {};
  const declared = Array.isArray(m.pages) && m.pages.length > 0;
  if (!declared) {
    const built = defaultPages({
      views: list(m.views) as never, actions: list(m.actions) as never, objects: list(m.objects) as never,
    });
    return { declared: false, pages: built.map((p) => rowOf(p, p)), full: false };
  }
  const pages: PageRow[] = [];
  for (const raw of list(m.pages)) {
    const id = str(raw.id);
    if (!id) continue;
    const page = readPage(raw) ?? { id, title: str(raw.title) || null, header: null, cols: 2, tabs: [], cells: [], sections: [], side: null, layout: null, regions: {}, bulk: [] };
    pages.push(rowOf(page, raw));
  }
  return { declared: true, pages, full: pages.length >= PAGE_CAPS.pages };
}

export interface RailRowView {
  page: string;
  /** The title or the id of the page that the row names. */
  pageName: string;
  label: string;
  icon: string;
}
export interface RailSectionView {
  title: string;
  rows: RailRowView[];
  full: boolean;
}
export interface RailView {
  /** False when the manifest has no `nav`, and so the sections are the default rail. */
  declared: boolean;
  sections: RailSectionView[];
  full: boolean;
}

/** The rail to draw. Indices match `nav` in the manifest, so an act can name a section and a row. */
export function railView(manifest: unknown): RailView {
  const m = isObj(manifest) ? manifest : {};
  const nav = list(m.nav);
  const pages = pagesView(manifest).pages;
  const name = (id: string) => pages.find((p) => p.id === id)?.title || id;
  if (!Array.isArray(m.nav) || nav.length === 0) {
    const fallback: RailSectionModel[] = railFor(pages.map((p) => ({ id: p.id, title: p.title })));
    return {
      declared: false, full: false,
      sections: fallback.map((s) => ({
        title: s.title,
        full: false,
        rows: s.rows.map((r) => ({ page: r.page, pageName: name(r.page), label: r.label, icon: r.icon })),
      })),
    };
  }
  return {
    declared: true,
    full: nav.length >= MAX_NAV_SECTIONS,
    sections: nav.map((s) => {
      const rows = list(s.rows).map((r) => ({
        page: str(r.page), pageName: name(str(r.page)),
        label: str(r.label), icon: str(r.icon) || DEFAULT_RAIL_ICON,
      }));
      return { title: str(s.title), rows, full: rows.length >= MAX_NAV_ROWS };
    }),
  };
}

/** The choices of columns: 1 to the cap. A choice under the widest cell is offered but not choosable. */
export function colsOptions(floor: number): { value: string; label: string; disabled?: boolean; hint?: string }[] {
  return Array.from({ length: PAGE_CAPS.maxCols }, (_, i) => {
    const n = i + 1;
    return n < floor ? { value: String(n), label: String(n), disabled: true, hint: COLS_HINT } : { value: String(n), label: String(n) };
  });
}

// ── The layout of one page (AF-8b-3b) ───────────────────────────────────────

export const CELL_CAP_NOTE = `A list holds at most ${PAGE_CAPS.cellsPerList} cells.`;
export const TAB_CAP_NOTE = `A page holds at most ${PAGE_CAPS.tabsPerPage} tabs.`;
export const BROKEN_NOTE = "This page has tabs and cells together. Fix it in the code.";
/** STU-AF7b: the editor has no control for sections, and a preset holds none. */
export const SECTIONS_NOTE = "This page uses sections, so you cannot change its layout here. Change it in the Code tab.";
/** The floor of the columns reads no section, so the picker is off on such a page (task 4365). */
export const SECTIONS_COLS_NOTE = "This page uses sections, so change its columns in the Code tab.";
/** STU-AF7e: the sections editor says why a page of sections takes no preset and no tab. */
export const SECTIONS_LAYOUT_WHY = "A page with sections takes no preset layout, so it keeps its sections.";
export const SECTIONS_TABS_WHY = "A page with sections takes no tabs, so add a section instead.";

/**
 * Why the editor refuses a change of columns, of layout or of tabs on this page, or null. A page of
 * sections refuses all three: `setPageCols`, `setPageLayout` and `addTab` return the same draft.
 */
export function sectionsPageWhy(manifest: unknown, pageId: string, kind: "cols" | "layout" | "tabs"): string | null {
  const m = isObj(manifest) ? manifest : {};
  const page = list(m.pages).find((p) => str(p.id) === pageId);
  if (!page || !hasSections(page)) return null;
  return kind === "cols" ? SECTIONS_COLS_NOTE : kind === "layout" ? SECTIONS_LAYOUT_WHY : SECTIONS_TABS_WHY;
}
export const USE_TABS_HINT = "All current cells go into the first tab. A blank title gets a default name.";
export const TAB_NAME_HINT = "A blank title gets a default name.";

/** The title of a new tab: what the member typed, or "Tab N" when it is blank. `count` is the tabs now on the page. */
export function tabTitleOrDefault(typed: string, count: number): string {
  const t = typeof typed === "string" ? typed.trim() : "";
  const n = Number.isInteger(count) && count >= 0 ? count : 0;
  return t || `Tab ${n + 1}`;
}

/** The two places of one cell move, one step up (-1) or down (+1) inside its list. The editor calls `moveCell` with these only. */
export function moveCellArgs(tabId: string | null, index: number, delta: -1 | 1): { from: Loc; to: Loc } {
  return { from: { tabId, index }, to: { tabId, index: index + delta } };
}

export interface LayoutCell {
  index: number;
  view: string;
  /** The title of the view, or its id when the view has no title. */
  viewLabel: string;
  span: number | null;
  /** The sentence that says why Remove is refused, or null when it is allowed. */
  removeWhy: string | null;
  canUp: boolean;
  canDown: boolean;
}
export interface LayoutList {
  /** Null for the cells of a flat page. */
  tabId: string | null;
  title: string;
  cells: LayoutCell[];
  /** Free slots in this list. */
  room: number;
  /** Tab acts. Always false and null for the list of a flat page. */
  tabCanUp: boolean;
  tabCanDown: boolean;
  tabWhy: string | null;
}
/** One region of a preset page, for the Pages tab (STU-LY-8b). */
export interface PresetRegionView {
  name: string;
  /** The block that the region takes, in words: "table". */
  block: string;
  cap: number;
  required: boolean;
  /** The views in the region now. A view that is no longer declared keeps its id as its label. */
  views: { id: string; label: string }[];
  /** The declared views of the right block that the region does not hold yet. */
  choices: { id: string; label: string }[];
  /** True when the region is below its cap. */
  room: boolean;
  /** One sentence when a required region has no view. */
  need: string | null;
}
export interface PresetView {
  layout: LayoutName;
  label: string;
  regions: PresetRegionView[];
}
export const PRESET_NOTE = "This page uses a preset layout. Choose the view of each region. The app draws the arrangement.";

export interface LayoutView {
  /** Set for a page with a preset (STU-LY-8b). Such a page is not `broken`, and it has no cell lists. */
  preset?: PresetView;
  flat: boolean;
  cols: number;
  lists: LayoutList[];
  tabCount: number;
  tabFull: boolean;
  /** The editor draws no control: the page has tabs and cells together, or neither, or it has sections. */
  broken: boolean;
  /** The sentence of a broken page, when it is not `BROKEN_NOTE`. */
  brokenWhy?: string;
  /** True for a page of sections and nothing else. The sections editor draws it (STU-AF7e). */
  sectioned?: boolean;
}

const EMPTY_LAYOUT: LayoutView = { flat: true, cols: 2, lists: [], tabCount: 0, tabFull: false, broken: false };

/** The views of the draft as choices: the id, and the title when the view has one. */
export function viewChoices(manifest: unknown): { id: string; label: string }[] {
  const m = isObj(manifest) ? manifest : {};
  return list(m.views).map((v) => ({ id: str(v.id), label: str(v.title).trim() || str(v.id) })).filter((v) => v.id);
}

/** The cells and tabs of one page, for the cells editor. Never throws. Junk gives an empty view. */
export function layoutView(
  manifest: unknown,
  pageId: string,
  views: { id: string; label: string }[] = viewChoices(manifest),
): LayoutView {
  try {
    const m = isObj(manifest) ? manifest : null;
    const page = m && Array.isArray(m.pages) ? list(m.pages).find((p) => str(p.id) === pageId) : undefined;
    if (!m || !page) return EMPTY_LAYOUT;
    const labels = new Map(views.map((v) => [v.id, v.label]));
    const cols = typeof page.cols === "number" && Number.isInteger(page.cols) && page.cols >= 1 && page.cols <= PAGE_CAPS.maxCols ? page.cols : 2;
    const tabs = Array.isArray(page.tabs) ? page.tabs : [];
    const flatCells = Array.isArray(page.cells) ? page.cells : [];
    const hasTabs = tabs.length > 0;
    const hasCells = flatCells.length > 0;
    // Before the preset test: a switch of layout keeps no section, so a page with sections takes none.
    if (hasSections(page)) {
      const only = !hasTabs && !hasCells && page.layout == null && page.regions == null;
      return { ...EMPTY_LAYOUT, flat: !hasTabs, cols, broken: true, brokenWhy: SECTIONS_NOTE, ...(only ? { sectioned: true } : {}) };
    }
    const presetName = str(page.layout);
    if ((LAYOUTS as readonly string[]).includes(presetName) && !hasTabs && !hasCells) {
      const layout = presetName as LayoutName;
      const raw = isObj(page.regions) ? page.regions : {};
      const regions: PresetRegionView[] = Object.entries(PRESET_REGIONS[layout]).map(([name, rule]) => {
        const held = (Array.isArray(raw[name]) ? (raw[name] as unknown[]) : []).map(str).filter(Boolean);
        const label = (id: string) => labels.get(id) || id;
        return {
          name, block: rule.block, cap: rule.cap, required: rule.required,
          views: held.map((id) => ({ id, label: label(id) })),
          choices: regionChoices(m, pageId, name).map((id) => ({ id, label: label(id) })),
          room: held.length < rule.cap,
          need: rule.required && held.length === 0 ? `Add a ${rule.block} view. The ${name} region needs one.` : null,
        };
      });
      return { flat: false, cols, lists: [], tabCount: 0, tabFull: false, broken: false,
        preset: { layout, label: PRESET_LABELS[layout], regions } };
    }
    if (hasTabs === hasCells) {
      return { flat: !hasTabs, cols, lists: [], tabCount: tabs.length, tabFull: tabs.length >= PAGE_CAPS.tabsPerPage, broken: true };
    }
    const typed = m as unknown as StudioManifest;
    const cellsOf = (raw: unknown[], tabId: string | null): LayoutCell[] => {
      // The index is the place in the RAW list, as `pageLayout` reads it. A junk entry is skipped in the output only.
      const out: LayoutCell[] = [];
      raw.forEach((c, index) => {
        if (!isObj(c)) return;
        out.push({
          index,
          view: str(c.view),
          viewLabel: labels.get(str(c.view)) || str(c.view),
          span: typeof c.span === "number" ? c.span : null,
          removeWhy: removeCellWhy(m, pageId, { tabId, index }),
          canUp: index > 0,
          canDown: index < raw.length - 1,
        });
      });
      return out;
    };
    if (!hasTabs) {
      return {
        flat: true, cols, tabCount: 0, tabFull: false, broken: false,
        lists: [{ tabId: null, title: "Cells", cells: cellsOf(flatCells, null), room: cellCapRoom(typed, pageId, null),
          tabCanUp: false, tabCanDown: false, tabWhy: null }],
      };
    }
    const real = tabs.filter(isObj);
    return {
      flat: false, cols, tabCount: real.length, tabFull: real.length >= PAGE_CAPS.tabsPerPage, broken: false,
      lists: real.map((t, i) => {
        const tabId = str(t.id);
        return {
          tabId, title: str(t.title) || tabId, cells: cellsOf(Array.isArray(t.cells) ? t.cells : [], tabId),
          room: cellCapRoom(typed, pageId, tabId), tabCanUp: i > 0, tabCanDown: i < real.length - 1,
          tabWhy: removeTabWhy(m, pageId, tabId),
        };
      }),
    };
  } catch {
    return EMPTY_LAYOUT;
  }
}

// ── The header of one page (task 4365, item 4) ──────────────────────────────

/**
 * The rules of `HeaderDef` and `HeaderCount` in `studio_manifest.py` (A2): the text and the label are
 * not blank, hold no control character, and stay under the cap in code points. The count names a
 * declared object. Any page takes a header, a page with a preset or with sections too.
 */
const CONTROL = /[\u0000-\u001f\u007f-\u009f]/;
const OBJECT_NAME = /^[a-z][a-z0-9_]{0,47}$/;

export const HEADER_BLANK = "A header cannot be empty, so the old text stays. To remove the header, press Remove header.";
export const HEADER_CONTROL = "Write plain text with no control character.";
export const HEADER_LONG = `A header holds at most ${PAGE_CAPS.headerText} characters.`;
export const COUNT_LABEL_LONG = `A count label holds at most ${PAGE_CAPS.countLabel} characters.`;
export const COUNT_NO_OBJECT = "Add an object to count its records.";
/** The count reads `object:<name>.list` through the door. The IDE save adds a missing plain list action. */
export const countListNote = (name: string): string =>
  `The count shows only when the app has an object:${name}.list action. Save adds it when it is missing.`;

/** Why A2 refuses this header text, or null. */
export function headerTextWhy(text: unknown): string | null {
  if (typeof text !== "string" || text.trim() === "") return HEADER_BLANK;
  if (CONTROL.test(text)) return HEADER_CONTROL;
  if (codePointLength(text) > PAGE_CAPS.headerText) return HEADER_LONG;
  return null;
}

/** Why A2 refuses this count label, or null. A blank label is no label, so it is allowed. */
export function countLabelWhy(label: unknown): string | null {
  if (typeof label !== "string" || label.trim() === "") return null;
  if (CONTROL.test(label)) return HEADER_CONTROL;
  if (codePointLength(label) > PAGE_CAPS.countLabel) return COUNT_LABEL_LONG;
  return null;
}

export interface HeaderView {
  /** The text, or "" when the page has no header. */
  text: string;
  has: boolean;
  count: { object: string; label: string } | null;
  /** The declared objects, as choices of the count. */
  objects: { value: string; label: string }[];
  /** False when the count names an object with no list action that the door takes. */
  countShows: boolean;
}

const objectsOf = (m: Obj): { value: string; label: string }[] =>
  list(m.objects).map((o) => ({ value: str(o.name), label: str(o.label).trim() || str(o.name) }))
    .filter((o) => OBJECT_NAME.test(o.value));

/** The header of one page, as the tab draws it. Never throws. */
export function headerView(manifest: unknown, pageId: string): HeaderView {
  const m = isObj(manifest) ? manifest : {};
  const page = list(m.pages).find((p) => str(p.id) === pageId);
  const h = page && isObj(page.header) ? page.header : null;
  const c = h && isObj(h.count) ? h.count : null;
  const count = c ? { object: str(c.object), label: str(c.label) } : null;
  return {
    text: h ? str(h.text) : "", has: !!h, count, objects: objectsOf(m),
    countShows: !count || countCanShow(m.actions, count.object),
  };
}

/** Replace the `header` of one page. `null` deletes the key. Every other key of the manifest stays. */
function withHeader(m: unknown, pageId: string, header: Obj | null): unknown {
  if (!isObj(m) || !Array.isArray(m.pages)) return m;
  const i = m.pages.findIndex((p) => isObj(p) && str(p.id) === pageId);
  if (i < 0) return m;
  const page = m.pages[i] as Obj;
  if (header === null && !("header" in page)) return m;
  const { header: _old, ...rest } = page;
  void _old;
  const next = header === null ? rest : "header" in page ? { ...page, header } : { ...rest, header };
  return { ...m, pages: put(m.pages as unknown[], i, next) };
}

const headerOf = (m: unknown, pageId: string): Obj | null => {
  const page = isObj(m) ? list(m.pages).find((p) => str(p.id) === pageId) : undefined;
  return page && isObj(page.header) ? page.header : null;
};

/** Add the header of a page, or set its text. A text that A2 refuses gives back the same draft. */
export function setHeaderText(m: unknown, pageId: string, text: string): unknown {
  if (headerTextWhy(text) !== null) return m;
  const h = headerOf(m, pageId);
  if (h && h.text === text) return m;
  return withHeader(m, pageId, h ? { ...h, text } : { text });
}

/** Remove the header of a page, with its count. */
export function removeHeader(m: unknown, pageId: string): unknown {
  return withHeader(m, pageId, null);
}

/** Count the records of a declared object. It needs a header. The label stays. */
export function setHeaderCount(m: unknown, pageId: string, object: string): unknown {
  const h = headerOf(m, pageId);
  if (!h || !isObj(m) || !objectsOf(m).some((o) => o.value === object)) return m;
  const c = isObj(h.count) ? h.count : null;
  if (c && c.object === object) return m;
  return withHeader(m, pageId, { ...h, count: c ? { ...c, object } : { object } });
}

/** Set the label of the count. A blank label deletes the key. A label that A2 refuses gives back the same draft. */
export function setCountLabel(m: unknown, pageId: string, label: string): unknown {
  const h = headerOf(m, pageId);
  const c = h && isObj(h.count) ? h.count : null;
  if (!h || !c || typeof label !== "string" || countLabelWhy(label) !== null) return m;
  const { label: _old, ...rest } = c;
  void _old;
  if (label.trim() === "") return "label" in c ? withHeader(m, pageId, { ...h, count: rest }) : m;
  if (c.label === label) return m;
  return withHeader(m, pageId, { ...h, count: { ...c, label } });
}

/** Remove only the count. The text stays. */
export function removeHeaderCount(m: unknown, pageId: string): unknown {
  const h = headerOf(m, pageId);
  if (!h || !("count" in h)) return m;
  const { count: _old, ...rest } = h;
  void _old;
  return withHeader(m, pageId, rest);
}
