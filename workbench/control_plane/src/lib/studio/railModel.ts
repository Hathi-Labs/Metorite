/**
 * The rail of a Studio app, as pure data (STU-AF2b, `ai_studio.md` §5.5).
 *
 * `railFor` turns the built pages and the declared `nav` into sections of rows. It draws nothing.
 * `StudioAppFrame.tsx` draws the rows. A row names a page that was built, so a click can never
 * reach a page that does not exist.
 */
import { MAX_NAV_COUNTS, MAX_NAV_ROWS, MAX_NAV_SECTIONS, type NavIcon, type NavSection } from "@/lib/studio/manifest";

/** The icon of a row that names none. */
export const DEFAULT_RAIL_ICON: NavIcon = "FileText";

/** The part of a built page that the rail reads. */
export interface RailPage {
  id: string;
  title?: string | null;
}

export interface RailRowModel {
  page: string;
  label: string;
  icon: NavIcon;
  /** The row shows a count (STU-AF3b). At most `MAX_NAV_COUNTS` rows of a rail hold it. */
  count?: boolean;
}

export interface RailSectionModel {
  /** Empty for the one untitled section of an app that declares no `nav`. */
  title: string;
  rows: RailRowModel[];
}

function pageLabel(page: RailPage): string {
  const title = typeof page.title === "string" ? page.title.trim() : "";
  return title || page.id;
}

/** The rail draws for two pages or more. An app with one page has nothing to pick. */
export function hasRail(pages: readonly RailPage[]): boolean {
  return pages.length > 1;
}

/** Sections of rows for the rail. Unknown page ids drop out, and so do sections left empty. A row keeps `count` for the first 8 only. */
export function railFor(
  pages: readonly RailPage[],
  nav?: readonly NavSection[] | null,
): RailSectionModel[] {
  const byId = new Map(pages.map((p) => [p.id, p] as const));
  const declared = Array.isArray(nav) ? nav : [];
  if (declared.length === 0) {
    const rows = pages.slice(0, MAX_NAV_ROWS).map((p) => ({
      page: p.id, label: pageLabel(p), icon: DEFAULT_RAIL_ICON,
    }));
    return rows.length > 0 ? [{ title: "", rows }] : [];
  }
  const out: RailSectionModel[] = [];
  let counts = 0;
  for (const section of declared.slice(0, MAX_NAV_SECTIONS)) {
    const rows: RailRowModel[] = [];
    for (const row of (section?.rows ?? []).slice(0, MAX_NAV_ROWS)) {
      const page = row ? byId.get(row.page) : undefined;
      if (!page) continue;
      const label = typeof row.label === "string" ? row.label.trim() : "";
      const counted = row.count === true && counts < MAX_NAV_COUNTS;
      if (counted) counts += 1;
      rows.push({
        page: page.id, label: label || pageLabel(page), icon: row.icon ?? DEFAULT_RAIL_ICON,
        ...(counted ? { count: true } : {}),
      });
    }
    if (rows.length > 0) out.push({ title: typeof section.title === "string" ? section.title : "", rows });
  }
  return out;
}

/**
 * The page that an app opens on (task 6781). With a declared menu it is the first row of `rail`, so the member lands
 * where the menu starts. The rail holds only the pages that the member reads. With no menu, or with no row left, it
 * is null: the first page of the manifest. A `page` that the address names always wins.
 * `was` is the page that the member already opened this way. It stays while the rail holds it, so a role that widens in
 * an open session does not take the page, and a half filled form, away.
 * SHARE-1g-2: with `roles`, the member has `can`. An app with no menu then opens on the first row of the rail too, and
 * never on a page that the rail hides. The owner and the flag off give no `roles`, so they keep the rule above.
 */
export function landingPage(
  pages: readonly RailPage[], nav: readonly NavSection[] | null | undefined, rail: readonly RailSectionModel[], asked: string | null,
  was: string | null = null, roles = false,
): string | null {
  if (asked !== null && pages.some((p) => p.id === asked)) return asked;
  if (!roles && (!Array.isArray(nav) || nav.length === 0)) return null;
  if (was !== null && rail.some((s) => s.rows.some((r) => r.page === was))) return was;
  return rail[0]?.rows[0]?.page ?? null;
}

/** What `visibleRail` needs to decide who reads a page. */
export interface RailReadContext {
  /** The member owns the app. The owner reads every installed object. */
  owner: boolean;
  /** The installed objects, by name, with the `access` of each. No `access` means an open object. */
  objects: ReadonlyMap<string, readonly Record<string, unknown>[] | null | undefined>;
  /** The object that a page lists, or null when the page lists none. */
  objectOf: (page: string) => string | null;
  /** SHARE-1f-2. Does the member read the object, by `can` (`mayRead`)? Absent: `objectReadable` answers. */
  reads?: (object: string) => boolean;
}

/**
 * C8 (`ai_studio.md` §5.5 rule 5): can this viewer read the object? An object with no `access` is
 * open. Each grant of `access` belongs to one role. A viewer who is not the owner holds no role yet
 * (`invoke.py _row_viewer`, C8b), so no grant applies, and a grant that reads `all` does not either.
 * The server says the same (`studio_access.scope_for` keeps only the grants of a held role). With the roles of an
 * install (`can`), `RailReadContext.reads` answers in its place. ⚠️ This only decides what the rail shows. The door
 * holds the rule.
 */
export function objectReadable(access: readonly Record<string, unknown>[] | null | undefined, owner: boolean): boolean {
  if (owner) return true;
  return !Array.isArray(access) || access.length === 0;
}

/**
 * Drop the rows that the viewer cannot read, and the sections left empty. A row whose page lists
 * an object that is not installed drops out too. A page that lists no object stays.
 */
export function visibleRail(sections: readonly RailSectionModel[], ctx: RailReadContext): RailSectionModel[] {
  const out: RailSectionModel[] = [];
  for (const section of sections) {
    const rows = section.rows.filter((row) => {
      const name = ctx.objectOf(row.page);
      if (name === null) return true;
      if (!ctx.objects.has(name)) return false;
      return ctx.reads ? ctx.reads(name) : objectReadable(ctx.objects.get(name), ctx.owner);
    });
    if (rows.length > 0) out.push({ ...section, rows });
  }
  return out;
}
