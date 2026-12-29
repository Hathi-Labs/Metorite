// The quick search (⌘K): which rows it shows, and in which order.
//
// ⚠️ Pure functions only. `app/ui/Find.tsx` draws what these decide, and
// `palette.test.ts` is the fence.
//
// 🔴 **The pages come from `lib/nav.ts`, never from a second list.** A copy
// would keep a page that the menu dropped.

import type { NavEntry } from "./nav";

export type JumpItem = {
  label: string;
  /** Small text on the row: the entry of a tab, or the slug of a customer. */
  hint: string;
  href: string;
  /** Lowercase words that the query also searches. */
  keywords: string;
};

/** One row for each page. A tab at the address of its entry adds its words to
 *  the entry, so one address never makes two rows. */
export function pageItems(nav: NavEntry[]): JumpItem[] {
  const out: JumpItem[] = [];
  for (const e of nav) {
    const own = e.tabs.find((t) => t.href === e.href);
    out.push({
      label: e.label,
      hint: own?.label ?? "",
      href: e.href,
      keywords: `${e.label} ${own?.label ?? ""} ${e.keywords} ${own?.keywords ?? ""}`.toLowerCase(),
    });
    for (const t of e.tabs) {
      if (t.href === e.href) continue;
      out.push({
        label: t.label,
        hint: e.label,
        href: t.href,
        keywords: `${t.label} ${e.label} ${t.keywords}`.toLowerCase(),
      });
    }
  }
  return out;
}

export function orgItems(
  orgs: { name?: unknown; slug?: unknown }[],
): JumpItem[] {
  return orgs
    .filter(
      (o): o is { name: string; slug: string } =>
        typeof o.name === "string" &&
        typeof o.slug === "string" &&
        o.slug !== "",
    )
    .map((o) => ({
      label: o.name,
      hint: o.slug,
      href: `/customers/${encodeURIComponent(o.slug)}`,
      keywords: `${o.name} ${o.slug} customer organization`.toLowerCase(),
    }));
}

/** Rank a match: label prefix beats a word start, beats a label substring,
 *  beats a keyword hit. Null means no match at all. */
function rank(item: JumpItem, q: string): number | null {
  const label = item.label.toLowerCase();
  if (label.startsWith(q)) return 0;
  if (label.split(/\s+/).some((w) => w.startsWith(q))) return 1;
  if (label.includes(q)) return 2;
  if (item.keywords.includes(q)) return 3;
  return null;
}

/** The rows to show. An empty query shows the list as given (pages first —
 *  the caller concatenates them first), capped the same way. */
export function filterJump(
  items: JumpItem[],
  query: string,
  limit = 8,
): JumpItem[] {
  const q = query.trim().toLowerCase();
  if (!q) return items.slice(0, limit);
  return items
    .map((item, i) => ({ item, i, r: rank(item, q) }))
    .filter((x): x is { item: JumpItem; i: number; r: number } => x.r !== null)
    .sort((a, b) => a.r - b.r || a.i - b.i)
    .slice(0, limit)
    .map((x) => x.item);
}
