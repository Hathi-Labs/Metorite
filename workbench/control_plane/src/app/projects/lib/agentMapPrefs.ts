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
import { OPEN_TREE, type TreeFolds } from "./agentTree";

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

/** A key of its own, so the People choice and the switch never write over the folds. */
export const foldsKey = (email: string): string => `metorite.agents-map-folds:${email.trim().toLowerCase()}`;

/**
 * The folds of the whole map of one member (AMR-7, task 4208). An empty or a
 * bad store gives every node open.
 */
export function readTreeFolds(email: string, store?: Store): TreeFolds {
  try {
    const text = storeOf(store)?.getItem(foldsKey(email));
    const body: unknown = text ? JSON.parse(text) : null;
    if (!body || typeof body !== "object") return OPEN_TREE;
    const { base, flip } = body as { base?: unknown; flip?: unknown };
    const ids = Array.isArray(flip) ? flip.filter((id): id is string => typeof id === "string") : [];
    return { base: base === "folded" ? "folded" : "open", flip: new Set(ids.slice(0, FOLDS_KEPT_MAX)) };
  } catch {
    return OPEN_TREE;
  }
}

export function writeTreeFolds(email: string, folds: TreeFolds, store?: Store): void {
  try {
    const body = { base: folds.base, flip: [...folds.flip].slice(0, FOLDS_KEPT_MAX) };
    storeOf(store)?.setItem(foldsKey(email), JSON.stringify(body));
  } catch {
    // A full or a blocked store: the folds last for this page only.
  }
}
