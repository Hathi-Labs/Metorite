/**
 * The filters that the Agents map keeps for each member (WS-MCP AMR-5, decision
 * G5, `agent_coordination.md` §3.12.8): the People choice and Active or All.
 *
 * AMR-7: the folds of the whole map stay for each member too, under a key of
 * their own.
 *
 * They live in `localStorage`. A browser can block it, so each call is inside
 * try and catch. An empty or a bad store gives the defaults.
 */
import type { MapMode } from "./agentScale";
import { OPEN_TREE, type TreeFolds, pruneFolds } from "./agentTree";

export interface MapPrefs {
  /** "", "me" or an address. */
  person: string;
  mode: MapMode;
}

export const DEFAULT_PREFS: MapPrefs = { person: "", mode: "active" };

type Store = Pick<Storage, "getItem" | "setItem">;

export const prefsKey = (email: string): string => `metorite.agents-map:${email.trim().toLowerCase()}`;

function storeOf(store?: Store): Store | null {
  if (store) return store;
  return typeof window === "undefined" ? null : window.localStorage;
}

export function readPrefs(email: string, store?: Store): MapPrefs {
  try {
    const text = storeOf(store)?.getItem(prefsKey(email));
    const body: unknown = text ? JSON.parse(text) : null;
    if (!body || typeof body !== "object") return DEFAULT_PREFS;
    const { person, mode } = body as { person?: unknown; mode?: unknown };
    return {
      person: typeof person === "string" ? person : DEFAULT_PREFS.person,
      mode: mode === "all" ? "all" : "active",
    };
  } catch {
    return DEFAULT_PREFS;
  }
}

export function writePrefs(email: string, prefs: MapPrefs, store?: Store): void {
  try {
    storeOf(store)?.setItem(prefsKey(email), JSON.stringify(prefs));
  } catch {
    // A full or a blocked store: the choice lasts for this page only.
  }
}

/* ── AMR-7: the folds of the whole map ──────────────────────────────────── */

/** The most fold ids that the store keeps. A longer list keeps the first ones. */
export const FOLDS_KEPT_MAX = 2000;

/**
 * A key of its own, so the People choice and the switch never write over the
 * folds. It holds the member AND the scope (the project id, or "" for the
 * whole organization), so the folds of one project never erase another's.
 */
export const foldsKey = (email: string, scope: string): string =>
  `metorite.agents-map-folds:${email.trim().toLowerCase()}:${scope}`;

/**
 * The folds of the whole map of one member in one scope (AMR-7, task 4208). An empty or a
 * bad store gives every node open.
 */
export function readTreeFolds(email: string, scope: string, store?: Store): TreeFolds {
  try {
    const text = storeOf(store)?.getItem(foldsKey(email, scope));
    const body: unknown = text ? JSON.parse(text) : null;
    if (!body || typeof body !== "object") return OPEN_TREE;
    const { base, flip } = body as { base?: unknown; flip?: unknown };
    const ids = Array.isArray(flip) ? flip.filter((id): id is string => typeof id === "string") : [];
    // The store keeps the oldest first, so the newest are at the end.
    return pruneFolds({ base: base === "folded" ? "folded" : "open", flip: new Set(ids) }, null, FOLDS_KEPT_MAX);
  } catch {
    return OPEN_TREE;
  }
}

/**
 * Keeps the folds of one member. `valid` holds the node ids of the whole tree
 * now: a fold of a node that is gone leaves the store. Past `FOLDS_KEPT_MAX`
 * the NEWEST folds stay.
 */
export function writeTreeFolds(
  email: string,
  scope: string,
  folds: TreeFolds,
  store?: Store,
  valid: ReadonlySet<string> | null = null,
): void {
  try {
    const kept = pruneFolds(folds, valid, FOLDS_KEPT_MAX);
    const body = { base: kept.base, flip: [...kept.flip] };
    storeOf(store)?.setItem(foldsKey(email, scope), JSON.stringify(body));
  } catch {
    // A full or a blocked store: the folds last for this page only.
  }
}

/* ── AMR-7: the minimap of the whole map ────────────────────────────────── */

export const minimapKey = (email: string): string => `metorite.agents-map-minimap:${email.trim().toLowerCase()}`;

/**
 * Whether the member shows the minimap. It starts hidden: only a member who
 * turned it on with the toggle sees it. An empty or a bad store gives false.
 */
export function readMinimap(email: string, store?: Store): boolean {
  try {
    return storeOf(store)?.getItem(minimapKey(email)) === "on";
  } catch {
    return false;
  }
}

export function writeMinimap(email: string, on: boolean, store?: Store): void {
  try {
    storeOf(store)?.setItem(minimapKey(email), on ? "on" : "off");
  } catch {
    // A full or a blocked store: the choice lasts for this page only.
  }
}

/* ── AMR-18: the dismiss of the one suggestion ──────────────────────────── */

/**
 * A key of its own for each member and each project. It holds one value: the
 * `${kind}:${subject}` of the last dismissed advice.
 */
export const adviceDismissKey = (email: string, projectId: string): string =>
  `metorite.agents-map-advice:${email.trim().toLowerCase()}:${projectId}`;

/** The value that a dismiss keeps. A new kind or a new subject gives a new value, so it draws again. */
export const adviceDismissValue = (advice: { kind: string; subject: string }): string => `${advice.kind}:${advice.subject}`;

/** The dismissed value of one member in one project, or null. A blocked store gives null. */
export function readAdviceDismiss(email: string, projectId: string, store?: Store): string | null {
  try {
    return storeOf(store)?.getItem(adviceDismissKey(email, projectId)) || null;
  } catch {
    return null;
  }
}

export function writeAdviceDismiss(email: string, projectId: string, value: string, store?: Store): void {
  try {
    storeOf(store)?.setItem(adviceDismissKey(email, projectId), value);
  } catch {
    // A full or a blocked store: the dismiss lasts for this page only.
  }
}
