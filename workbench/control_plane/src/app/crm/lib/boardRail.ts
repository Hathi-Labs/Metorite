// ── The CRM rail on the Deals board (CRM-UX-3, task 4627) ──────────────────
//
// At 1440 px the app rail and the CRM rail took a third of the width, and the
// board showed 3 of 6 stages. So the rail starts folded on the Deals board, at
// every width. The toggle in the title bar opens it. This browser keeps the
// member's choice for each member and organization. Off the board, the shared
// `useRailFold` rule applies as before.
//
// Pure, so the rule has tests without a browser. Every read and write is in a
// try/catch: a blocked store loses the choice and nothing else.

import { localStore } from "./emptyStages";

/** The key prefix. The scope `<email>|<organizationId>` follows it. */
export const BOARD_RAIL_PREFIX = "metorite:crm:board-rail:";

type Store = Pick<Storage, "getItem" | "setItem">;

/** The key of one member's choice, or null with no member to name. */
export function boardRailKey(scope: string | null | undefined): string | null {
  if (!scope || !scope.includes("|")) return null;
  return `${BOARD_RAIL_PREFIX}${scope}`;
}

/** The member's stored choice on the board, or null when there is none. */
export function readBoardRail(
  scope: string | null | undefined,
  store: Store | null = localStore()
): boolean | null {
  const key = boardRailKey(scope);
  if (!key || !store) return null;
  try {
    const raw = store.getItem(key);
    return raw === "open" ? true : raw === "folded" ? false : null;
  } catch {
    return null;
  }
}

/** Keep the member's choice. Never throws. */
export function writeBoardRail(
  scope: string | null | undefined,
  open: boolean,
  store: Store | null = localStore()
): void {
  const key = boardRailKey(scope);
  if (!key || !store) return;
  try {
    store.setItem(key, open ? "open" : "folded");
  } catch {
    // Private window or blocked site data: the choice lasts for this visit.
  }
}

/**
 * Is the rail open? On the board the stored choice wins, and with none the
 * rail is folded. Off the board, `normalOpen` (the width rule) decides.
 */
export function railOpenFor(board: boolean, stored: boolean | null, normalOpen: boolean): boolean {
  return board ? stored ?? false : normalOpen;
}
