/**
 * Map or List: how the desktop draws the whole Agents map (WS-MCP AMR-21,
 * task 4379, `agent_coordination.md` §3.12.22).
 *
 * The choice is kept for each ACCOUNT in `localStorage`, under the member
 * scope `<email>|<orgId>` of `chatScope` in `lib/sessions.ts`. The shell keys
 * its per-account copies the same way (`shellCacheKey`), so two accounts on
 * one browser never read each other's choice. A sign-out clears it, through
 * `clearSignedOutAccount` and `clearAccountNamespaces`.
 *
 * AMR-20d (task 4597, owner, 2026-11-30): "Group by machine" is kept the
 * same way, under its own prefix. It is ON when the account keeps no choice,
 * so the map shows the machine level by default. A kept OFF wins. The same
 * sign-out clears it (`clearMapLayouts`).
 *
 * ⚠️ This file imports almost nothing, because `lib/sessions.ts` imports it.
 *
 * Fence: `agentMapLayout.test.ts`.
 */
import { clearAccountKeys } from "@/lib/shell/shellCache";

/** The storage calls that this file uses. A test passes a fake. */
type Store = Pick<Storage, "getItem" | "setItem">;

function storeOf(store?: Store): Store | null {
  if (store) return store;
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null;
  }
}

/** How the desktop draws the whole map: the canvas, or the foldable outline. */
export type MapLayout = "map" | "list";

export const DEFAULT_LAYOUT: MapLayout = "map";

/** The prefix of the key. The rest is the member scope, `<email>|<orgId>`. */
export const LAYOUT_PREFIX = "cc-agents-map-layout:";

/** The key of one account's choice, or null with no account to name. */
export function layoutKey(scope: string | null | undefined): string | null {
  if (!scope || !scope.includes("|")) return null;
  return `${LAYOUT_PREFIX}${scope}`;
}

/** The kept choice of one account. No account, an empty or a bad store gives Map. */
export function readLayout(scope: string | null | undefined, store?: Store): MapLayout {
  const key = layoutKey(scope);
  if (!key) return DEFAULT_LAYOUT;
  try {
    return storeOf(store)?.getItem(key) === "list" ? "list" : DEFAULT_LAYOUT;
  } catch {
    return DEFAULT_LAYOUT;
  }
}

/** Keeps the choice of one account. With no account it keeps nothing. Never throws. */
export function writeLayout(scope: string | null | undefined, layout: MapLayout, store?: Store): void {
  const key = layoutKey(scope);
  if (!key) return;
  try {
    storeOf(store)?.setItem(key, layout);
  } catch {
    // A full or a blocked store: the choice lasts for this page only.
  }
}

/* ── Group by machine (AMR-20d) ─────────────────────────────────────────── */

/** AMR-20d (owner, 2026-11-30): the machine level shows when the account keeps no choice. */
export const DEFAULT_BY_MACHINE = true;

/** The prefix of the key of "Group by machine". The rest is the member scope, `<email>|<orgId>`. */
export const BY_MACHINE_PREFIX = "cc-agents-map-by-machine:";

/** The key of one account's "Group by machine", or null with no account to name. */
export function byMachineKey(scope: string | null | undefined): string | null {
  if (!scope || !scope.includes("|")) return null;
  return `${BY_MACHINE_PREFIX}${scope}`;
}

/** The kept "Group by machine" of one account. No account, no choice, a bad value or a bad store gives ON. */
export function readByMachine(scope: string | null | undefined, store?: Store): boolean {
  const key = byMachineKey(scope);
  if (!key) return DEFAULT_BY_MACHINE;
  try {
    const kept = storeOf(store)?.getItem(key);
    return kept === "off" ? false : kept === "on" ? true : DEFAULT_BY_MACHINE;
  } catch {
    return DEFAULT_BY_MACHINE;
  }
}

/** Keeps "Group by machine" of one account. With no account it keeps nothing. Never throws. */
export function writeByMachine(scope: string | null | undefined, on: boolean, store?: Store): void {
  const key = byMachineKey(scope);
  if (!key) return;
  try {
    storeOf(store)?.setItem(key, on ? "on" : "off");
  } catch {
    // A full or a blocked store: the choice lasts for this page only.
  }
}

/** Removes the kept choices of these emails, in every organization: Map or List, and Group by machine. Never throws. */
export function clearMapLayouts(emails: readonly string[]): void {
  clearAccountKeys(LAYOUT_PREFIX, emails);
  clearAccountKeys(BY_MACHINE_PREFIX, emails);
}
