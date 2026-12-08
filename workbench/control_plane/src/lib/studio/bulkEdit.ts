/**
 * STU-LY-2b: the `bulk` ids of a page after an edit of the draft (`studio_layouts.md` section 6).
 * Pure: no React, no I/O. It works on `unknown`, never changes its input and never throws.
 *
 * `layoutEdit.ts` calls it when a page changes its layout or its `main` view, and `draftEdit.ts`
 * calls it when the object of a view changes. The one validator stays `_check_bulk` of
 * `studio_manifest.py`. This file only keeps an edit from leaving an id that it would refuse.
 * It is a leaf, so that `draftEdit.ts` takes no import cycle.
 *
 * Fence: `bulkEdit.test.ts`.
 */
import { bulkActionsFor } from "./bulkAction";
import { viewObjectName } from "./pageModel";
import type { DeclaredAction } from "./realDoor";

type Obj = Record<string, unknown>;
const isObj = (v: unknown): v is Obj => !!v && typeof v === "object" && !Array.isArray(v);
const str = (v: unknown): string => (typeof v === "string" ? v : "");
const list = (v: unknown): Obj[] => (Array.isArray(v) ? v.filter(isObj) : []);

/** The id of the `main` view of a page, or "". */
export function mainViewOf(page: Obj): string {
  const main = isObj(page.regions) ? page.regions.main : undefined;
  return Array.isArray(main) ? str(main[0]) : "";
}

/**
 * Take out of `bulk`, on each page that `affects` names, each id that no longer fits.
 * A page that is no table workspace holds no `bulk`. In a table workspace the object of the `main`
 * view decides which actions run on one record. With no `main` view the ids stay, because the
 * validator refuses that page for the view first. An empty `bulk` goes. Returns the same object when
 * nothing changes.
 */
export function pruneBulk(m: unknown, affects: (page: Obj) => boolean): unknown {
  if (!isObj(m) || !Array.isArray(m.pages)) return m;
  const actions = list(m.actions) as unknown as DeclaredAction[];
  let changed = false;
  const pages = m.pages.map((p) => {
    if (!isObj(p) || !("bulk" in p) || !affects(p)) return p;
    let keep: string[] = [];
    if (str(p.layout) === "table_workspace") {
      const main = mainViewOf(p);
      const view = list(m.views).find((v) => str(v.id) === main);
      if (!view) return p;
      const object = viewObjectName(view, actions);
      const ids = Array.isArray(p.bulk) ? p.bulk.map(str) : [];
      keep = object ? bulkActionsFor(ids, { actions, owner: true }, object).map((a) => a.action) : [];
      if (Array.isArray(p.bulk) && keep.length === p.bulk.length) return p;
    }
    changed = true;
    const { bulk: _b, ...rest } = p;
    void _b;
    return keep.length > 0 ? { ...rest, bulk: keep } : rest;
  });
  return changed ? { ...m, pages } : m;
}
