/**
 * The edits of the `sections` of one page, for the Pages tab of the Studio IDE (STU-AF7e, task 4861).
 *
 * Every function here is pure. It never throws and never changes its input. A bad request returns
 * the SAME input object, so `applyFrame` sends nothing. An edit replaces only the `sections` of the
 * page, so every other key of the manifest and of the page stays, in its order.
 *
 * **The server rules that bind each result** (`SectionDef` and `_check_pages` in `studio_manifest.py`):
 * - A page holds tabs, cells or sections, and one only. So the last section never goes.
 * - A page holds at most `PAGE_CAPS.sectionsPerPage` sections.
 * - A section has a dashed id, unique in its page, and a title that is not blank, holds no control
 *   character and holds at most `PAGE_CAPS.sectionTitle` code points.
 * - A section holds 1 to `PAGE_CAPS.cellsPerSection` cells. All the sections of a page hold at most
 *   `PAGE_CAPS.cellsPerList` cells.
 * - A cell names a declared view.
 *
 * A cell leaves only through `keepCounts`, so a counted rail row keeps its table or board.
 */
import { codePointLength } from "./codePoints";
import { nameFrom } from "./draftEdit";
import { isObj, put, shifted } from "./frameEdit";
import { hasSections } from "./layoutEdit";
import { PAGE_CAPS } from "./pageModel";
import { COUNT_WHY, keepCounts } from "./tabEdit";

type Obj = Record<string, unknown>;
const str = (v: unknown): string => (typeof v === "string" ? v : "");
const list = (v: unknown): Obj[] => (Array.isArray(v) ? v.filter(isObj) : []);
const DASHED = /^[a-z][a-z0-9_-]{0,47}$/;
/** The same rule as the header text: `_plain_text` in `studio_manifest.py`. */
const CONTROL = /[\u0000-\u001f\u007f-\u009f]/;

export const SECTION_TITLE_BLANK = "A section title cannot be empty, so the old title stays.";
export const SECTION_TITLE_CONTROL = "Write plain text with no control character, so the old title stays.";
export const SECTION_TITLE_LONG = `A section title holds at most ${PAGE_CAPS.sectionTitle} characters, so the old title stays.`;
export const LAST_SECTION_WHY = "A page needs one section. Delete the page instead.";
export const SECTION_LAST_CELL_WHY = "A section needs one cell. Remove the section instead.";
export const SECTION_FULL = `A section holds at most ${PAGE_CAPS.cellsPerSection} cells.`;
export const SECTIONS_FULL = `A page holds at most ${PAGE_CAPS.sectionsPerPage} sections.`;
export const SECTION_CELLS_FULL = `A page holds at most ${PAGE_CAPS.cellsPerList} cells in all sections.`;
export const SECTION_HINT = "A blank title gets a default name.";

/** Why A2 refuses this title of a section, or null. The sentence says that the old title stays. */
export function sectionTitleWhy(text: unknown): string | null {
  if (typeof text !== "string" || text.trim() === "") return SECTION_TITLE_BLANK;
  if (CONTROL.test(text)) return SECTION_TITLE_CONTROL;
  if (codePointLength(text) > PAGE_CAPS.sectionTitle) return SECTION_TITLE_LONG;
  return null;
}

/** Why A2 refuses the title of a NEW section, or null. A blank title is allowed: it gets "Section N". */
export function newSectionTitleWhy(text: unknown): string | null {
  if (typeof text !== "string" || text.trim() === "") return null;
  if (CONTROL.test(text)) return SECTION_TITLE_CONTROL;
  if (codePointLength(text) > PAGE_CAPS.sectionTitle) return SECTION_TITLE_LONG;
  return null;
}

type At = { m: Obj; i: number; page: Obj; sections: Obj[] };

/** The page, when it is a page of sections and nothing else. Junk entries make it null, so no edit drops one. */
function sectionsAt(m: unknown, pageId: string): At | null {
  if (!isObj(m) || !Array.isArray(m.pages) || typeof pageId !== "string") return null;
  const i = m.pages.findIndex((p) => isObj(p) && str(p.id) === pageId);
  if (i < 0) return null;
  const page = m.pages[i] as Obj;
  if (!hasSections(page) || (Array.isArray(page.tabs) && page.tabs.length > 0)) return null;
  if ((Array.isArray(page.cells) && page.cells.length > 0) || page.layout != null) return null;
  const raw = page.sections as unknown[];
  if (!raw.every((s) => isObj(s) && Array.isArray(s.cells))) return null;
  return { m, i, page, sections: raw as Obj[] };
}

const withSections = (at: At, sections: Obj[]): Obj =>
  ({ ...at.m, pages: put(at.m.pages as unknown[], at.i, { ...at.page, sections }) });

const indexOf = (at: At, sectionId: string) => at.sections.findIndex((s) => str(s.id) === sectionId);
const cellsOf = (s: Obj): unknown[] => s.cells as unknown[];
const total = (at: At): number => at.sections.reduce((n, s) => n + cellsOf(s).length, 0);
const declared = (m: Obj, viewId: string): boolean => list(m.views).some((v) => str(v.id) === viewId);

/** The title of a new section: what the member typed, or "Section N" when it is blank. */
export function sectionTitleOrDefault(typed: string, count: number): string {
  const t = typeof typed === "string" ? typed.trim() : "";
  return t || `Section ${count + 1}`;
}

/**
 * Add a section at the end, with one first cell of a declared view. The id comes from the title,
 * dashed and unique in the page. A blank title gets "Section N". Refused past a cap.
 */
export function addPageSection(m: unknown, pageId: string, title: string, viewId: string): unknown {
  const at = sectionsAt(m, pageId);
  if (!at || typeof title !== "string" || newSectionTitleWhy(title) !== null) return m;
  if (at.sections.length >= PAGE_CAPS.sectionsPerPage || total(at) >= PAGE_CAPS.cellsPerList) return m;
  if (!declared(at.m, viewId)) return m;
  const shown = sectionTitleOrDefault(title, at.sections.length);
  const taken = new Set(at.sections.map((s) => str(s.id)));
  let id = nameFrom(shown, taken, "section", "-");
  if (!DASHED.test(id)) id = nameFrom("section", taken, "section", "-");
  if (!DASHED.test(id)) return m;
  return withSections(at, [...at.sections, { id, title: shown, cells: [{ view: viewId }] }]);
}

/** Set the title of a section. The id stays, because a viewer keeps the fold state under it. */
export function renamePageSection(m: unknown, pageId: string, sectionId: string, title: string): unknown {
  const at = sectionsAt(m, pageId);
  const si = at ? indexOf(at, sectionId) : -1;
  if (!at || si < 0 || sectionTitleWhy(title) !== null || at.sections[si].title === title) return m;
  return withSections(at, put(at.sections, si, { ...at.sections[si], title }));
}

/** Move a section up (`delta` below 0) or down. The order is the only change. Ends clamp. */
export function movePageSection(m: unknown, pageId: string, sectionId: string, delta: number): unknown {
  const at = sectionsAt(m, pageId);
  const next = at ? shifted(at.sections, indexOf(at, sectionId), delta) : null;
  return at && next ? withSections(at, next) : m;
}

function removeSectionRaw(m: unknown, pageId: string, sectionId: string): unknown {
  const at = sectionsAt(m, pageId);
  const si = at ? indexOf(at, sectionId) : -1;
  if (!at || si < 0 || at.sections.length <= 1) return m;
  return withSections(at, at.sections.filter((_, j) => j !== si));
}

/** Remove a section with its cells. The last section stays, and so does a counted rail row's table. */
export function removePageSection(m: unknown, pageId: string, sectionId: string): unknown {
  return keepCounts(m, removeSectionRaw(m, pageId, sectionId));
}

/** Why `removePageSection` refuses, as one sentence. Null when it is allowed or the request is bad. */
export function removePageSectionWhy(m: unknown, pageId: string, sectionId: string): string | null {
  const at = sectionsAt(m, pageId);
  if (!at || indexOf(at, sectionId) < 0) return null;
  if (at.sections.length <= 1) return LAST_SECTION_WHY;
  const raw = removeSectionRaw(m, pageId, sectionId);
  return raw !== m && keepCounts(m, raw) === m ? COUNT_WHY : null;
}

/** Add a cell of a declared view at the end of a section. Refused when the section or the page is full. */
export function addSectionCell(m: unknown, pageId: string, sectionId: string, viewId: string): unknown {
  const at = sectionsAt(m, pageId);
  const si = at ? indexOf(at, sectionId) : -1;
  if (!at || si < 0 || !declared(at.m, viewId)) return m;
  const cells = cellsOf(at.sections[si]);
  if (cells.length >= PAGE_CAPS.cellsPerSection || total(at) >= PAGE_CAPS.cellsPerList) return m;
  return withSections(at, put(at.sections, si, { ...at.sections[si], cells: [...cells, { view: viewId }] }));
}

function removeCellRaw(m: unknown, pageId: string, sectionId: string, index: number): unknown {
  const at = sectionsAt(m, pageId);
  const si = at ? indexOf(at, sectionId) : -1;
  if (!at || si < 0) return m;
  const cells = cellsOf(at.sections[si]);
  if (!Number.isInteger(index) || index < 0 || index >= cells.length || cells.length <= 1) return m;
  return withSections(at, put(at.sections, si, { ...at.sections[si], cells: cells.filter((_, j) => j !== index) }));
}

/** Remove a cell of a section. A section keeps one cell, and a counted rail row keeps its table. */
export function removeSectionCell(m: unknown, pageId: string, sectionId: string, index: number): unknown {
  return keepCounts(m, removeCellRaw(m, pageId, sectionId, index));
}

/** Why `removeSectionCell` refuses, as one sentence. Null when it is allowed or the request is bad. */
export function removeSectionCellWhy(m: unknown, pageId: string, sectionId: string, index: number): string | null {
  const at = sectionsAt(m, pageId);
  const si = at ? indexOf(at, sectionId) : -1;
  if (!at || si < 0) return null;
  if (cellsOf(at.sections[si]).length <= 1) return SECTION_LAST_CELL_WHY;
  const raw = removeCellRaw(m, pageId, sectionId, index);
  return raw !== m && keepCounts(m, raw) === m ? COUNT_WHY : null;
}

/**
 * Move a cell to the end of another section of the same page. The cells of the page stay the same,
 * so no count changes. Refused when the cell is the last of its section, or the target is full.
 */
export function moveSectionCell(m: unknown, pageId: string, sectionId: string, index: number, toSectionId: string): unknown {
  const at = sectionsAt(m, pageId);
  if (!at || sectionId === toSectionId) return m;
  const si = indexOf(at, sectionId);
  const ti = indexOf(at, toSectionId);
  if (si < 0 || ti < 0) return m;
  const src = cellsOf(at.sections[si]);
  const dst = cellsOf(at.sections[ti]);
  if (!Number.isInteger(index) || index < 0 || index >= src.length || src.length <= 1) return m;
  if (dst.length >= PAGE_CAPS.cellsPerSection) return m;
  const sections = at.sections.map((s, j) =>
    j === si ? { ...s, cells: src.filter((_, k) => k !== index) }
      : j === ti ? { ...s, cells: [...dst, src[index]] } : s);
  return withSections(at, sections);
}

// ── The view of the editor ──────────────────────────────────────────────────

export interface SectionCellView {
  index: number;
  view: string;
  viewLabel: string;
  /** Why Remove is refused, or null. */
  removeWhy: string | null;
}
export interface SectionView {
  id: string;
  title: string;
  cells: SectionCellView[];
  canUp: boolean;
  canDown: boolean;
  removeWhy: string | null;
  /** True when the section or the page takes no more cell. */
  full: boolean;
  /** The other sections, as targets of a cell move. A full one is not choosable. */
  targets: { id: string; title: string; full: boolean }[];
}
export interface SectionsView {
  sections: SectionView[];
  /** Why Add section is off, or null. */
  addWhy: string | null;
  /** The sentence when the page holds all the cells that it can, or null. */
  cellsFullWhy: string | null;
}

/** The sections of one page, for the editor. Null for a page that is not a page of sections. Never throws. */
export function sectionsView(manifest: unknown, pageId: string, views: { id: string; label: string }[]): SectionsView | null {
  const at = sectionsAt(manifest, pageId);
  if (!at) return null;
  const labels = new Map(views.map((v) => [v.id, v.label]));
  const pageFull = total(at) >= PAGE_CAPS.cellsPerList;
  const sectionFull = (s: Obj) => cellsOf(s).length >= PAGE_CAPS.cellsPerSection;
  return {
    addWhy: at.sections.length >= PAGE_CAPS.sectionsPerPage ? SECTIONS_FULL : pageFull ? SECTION_CELLS_FULL : null,
    cellsFullWhy: pageFull ? SECTION_CELLS_FULL : null,
    sections: at.sections.map((s, si) => {
      const id = str(s.id);
      const cells: SectionCellView[] = [];
      cellsOf(s).forEach((c, index) => {
        const view = isObj(c) ? str(c.view) : "";
        cells.push({ index, view, viewLabel: labels.get(view) || view, removeWhy: removeSectionCellWhy(manifest, pageId, id, index) });
      });
      return {
        id, title: str(s.title), cells,
        canUp: si > 0, canDown: si < at.sections.length - 1,
        removeWhy: removePageSectionWhy(manifest, pageId, id),
        full: sectionFull(s) || pageFull,
        targets: at.sections.filter((_, j) => j !== si).map((o) => ({ id: str(o.id), title: str(o.title) || str(o.id), full: sectionFull(o) })),
      };
    }),
  };
}
