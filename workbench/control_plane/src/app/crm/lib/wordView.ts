// ── The one gate of the filter words on the CRM page (CRM-UI-1, task 3705) ──
//
// Spec: project-docs/specs/crm_platform.md section 21.3a.
//
// The page reads its view from the URL ONCE, and gives it to `wordView`. The
// result is the view of the whole page. So each path reads the words of this
// one function: the chips, the controls and the count of the bar, the list,
// both boards, the lanes, the export and Refresh, each write of a change or
// a Clear, and the body of Save view. `savedWordsDropped` reads the open
// saved view, and it decides whether "Update view" may write.
//
// The rules of a word:
// - A word that the page cannot apply is never in the view. So no chip shows
//   it, no request sends it, no write keeps it and no save stores it.
// - A note names it.
// - While the open saved view stores such a word, "Update view" is off.
//
// A view with no word comes back as the SAME object, so each old filter
// (picks, ranges, search, owner, stage, source, sort) takes the path of
// before. Fences: `components/crmUI1.test.ts`, `components/crmUI1Pin.test.ts`.

import { type FieldLayout } from "./fieldLayout";
import type { FieldDef } from "./fields";
import { numberFilterValue } from "./filterBar";
import { parseWordName, pruneWords, wordName } from "./filterWords";
import type { SavedView } from "./savedViews";
import type { CrmView } from "./urlState";

/** The layout that checks the words: absent while it loads, or when it failed. */
export type WordCheck = {
  layout: FieldLayout | null;
  loading: boolean;
};

export type WordView = {
  /** The view of the page: only the words that the list applies. */
  view: CrmView;
  /**
   * The URL holds words, and no layout checks them: `waiting` while it loads,
   * `unchecked` when the read failed. The page then reads nothing, so the
   * list is never read wider.
   */
  held: "waiting" | "unchecked" | null;
  /** The names of the words of the URL that the page does not apply. */
  dropped: string[];
};

/** The view with no word at all. */
function bare(view: CrmView): CrmView {
  const { words: _words, ...rest } = view;
  void _words;
  return rest;
}

/**
 * The view of the page for the view of the URL. A URL with no word gives the
 * same object back. With words, the view holds only the words that the
 * layout says the list applies (`pruneWords`). While no layout checks them,
 * the view holds no word and the page holds the list.
 */
export function wordView(
  url: CrmView,
  check: WordCheck,
  defs: readonly FieldDef[] | null | undefined,
): WordView {
  const words = url.words ?? {};
  const names = Object.keys(words);
  if (names.length === 0) return { view: url, held: null, dropped: [] };
  if (check.layout === null) {
    return check.loading
      ? { view: bare(url), held: "waiting", dropped: [] }
      : { view: bare(url), held: "unchecked", dropped: names.map((n) => wordName(n, defs)) };
  }
  const kept = pruneWords(words, check.layout, numberFilterValue);
  if (kept.removed.length === 0) return { view: url, held: null, dropped: [] };
  return {
    view: kept.words ? { ...bare(url), words: kept.words } : bare(url),
    held: null,
    dropped: kept.removed,
  };
}

/**
 * The names of the words that the open saved view stores and the page does
 * not apply: each word of `skipped_filters` (the read left it out), and each
 * word of `filters.custom_words` that `pruneWords` drops. A retired pick of
 * `skipped_filters` is no word, and it stays out, as before.
 */
export function savedWordsDropped(
  saved: SavedView | null,
  check: WordCheck,
  defs: readonly FieldDef[] | null | undefined,
): string[] {
  if (!saved) return [];
  const known = new Set((defs ?? []).map((d) => d.key));
  const skipped = (saved.skipped_filters ?? [])
    .filter((name) => parseWordName(name, known) !== null)
    .map((name) => wordName(name, defs));
  const stored = saved.filters?.custom_words ?? {};
  const unapplied =
    Object.keys(stored).length === 0
      ? []
      : check.layout === null
        ? Object.keys(stored).map((name) => wordName(name, defs))
        : pruneWords(stored, check.layout, numberFilterValue).removed;
  return [...new Set([...skipped, ...unapplied])];
}

/**
 * Why "Update view" must not write over the open saved view, or null. The
 * PATCH replaces the stored filters, so it would delete each word that the
 * page does not apply. The reason reads the saved view and not the URL. So it
 * holds after each change, Clear, reload and Back, until the member selects
 * another view.
 */
export function updateBlockOf(dropped: readonly string[]): string | null {
  if (dropped.length === 0) return null;
  return (
    `Update view would delete ${dropped.join(", ")}, because this list cannot apply ` +
    `${dropped.length === 1 ? "it" : "them"}. Use Save view to keep this screen as a new view.`
  );
}

/** The note that names each word that the page does not apply, or null. */
export function droppedWordsNote(dropped: readonly string[]): string | null {
  if (dropped.length === 0) return null;
  return dropped.length === 1
    ? `A filter was removed: ${dropped[0]}. This list cannot apply it.`
    : `Filters were removed: ${dropped.join(", ")}. This list cannot apply them.`;
}
