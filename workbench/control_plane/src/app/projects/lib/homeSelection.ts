/**
 * The Projects dashboard selects no space (AH-6 fix round, task 5367,
 * `navigation_shell.md` §4.6.9b).
 *
 * `/projects/home` draws the Projects page with the dashboard in its canvas.
 * No space is on screen there. So the page selects none: no board read, no
 * analytics, no ⌘K command for a space, and no Views sheet act on a space the
 * member cannot see. Bare `/projects` keeps its default: the first live space.
 *
 * Pure, so `homeSelection.test.ts` reaches each rule.
 */

interface Root {
  id: string;
  archived_at?: string | null;
}

/**
 * The next selection of the default-selection effect, or `undefined` to keep
 * the current one.
 *
 * - On the dashboard: no space. A selection that a write left behind goes.
 * - No visible root: nothing.
 * - A selection that is still visible stays.
 * - Else the first root that is not filed (WS-64).
 */
export function defaultSelection<T extends Root>(
  roots: readonly T[],
  selected: { id: string } | null,
  onHome: boolean,
): T | null | undefined {
  if (onHome) return selected === null ? undefined : null;
  if (roots.length === 0) return selected === null ? undefined : null;
  if (selected && JSON.stringify(roots).includes(`"${selected.id}"`)) return undefined;
  return roots.find((root) => !root.archived_at) ?? null;
}

/**
 * The sheet a phone tab opens. On the dashboard no space is on screen, so
 * "Views" opens the Projects sheet, where the member picks a place.
 */
export function phoneSheetFor(tab: "projects-tree" | "projects-views", onHome: boolean): "tree" | "views" {
  if (tab === "projects-tree" || onHome) return "tree";
  return "views";
}

/**
 * Where a space made from the dashboard opens: `/projects` with the space
 * selected, the deep link that a press on a space of the nav uses.
 */
export function newSpaceHref(id: string): string {
  return `/projects?project=${encodeURIComponent(id)}`;
}
