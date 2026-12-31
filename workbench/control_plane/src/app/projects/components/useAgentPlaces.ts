"use client";

/**
 * The places where the member can start an agent (FORGE-W5). ONE reader of
 * `GET /agent-access/connections` (`listMyAgents`) for the agent block. The rules
 * that turn rows into places are in `lib/agentBlock.ts`.
 *
 * The answer is kept for a minute in memory, so a second task card opens with
 * no wait and no jump. `null` means the read has not answered.
 *
 * FORGE-READY (§21.6): the read names the task, because a computer can have a
 * folder for one project and not for another. So each answer is kept under its
 * task, and an answer of one task never shows for another. An answer with no
 * `ready` key is the same for each task, so each card uses it, as before.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import {
  MY_AGENTS_KEY,
  type MyAgents,
  type PlaceLeft,
  type PlaceScope,
  listMyAgents,
  placeScopeQuery,
} from "@/app/integrations/lib/agents";
import { subscribe } from "@/lib/dataCache";

import { type BlockPlace, type PickPlace, type ReadyPlaces, isCloudPlace, pickerPlaces, placesOf, withAliases } from "../lib/agentBlock";
import { leftOfRow, notReadyPlaces, readyMode } from "../lib/agentPlaces";

/** The part of the answer that the block reads. */
type Held = Pick<MyAgents, "connections" | "cloudPlaces"> & Partial<Pick<MyAgents, "quickStart">>;

const KEEP_MS = 60_000;
/** The kept answers, by the query of the read. */
const kept = new Map<string, { at: number; rows: Held }>();

/** Forget the kept answers. A connect in another tab, a refusal, or a test, calls it. */
export function forgetPlaces(): void {
  kept.clear();
}

// CLD-3b: the "AI agents" page changed the list, so the kept answer is old. A
// member who adds a place there sees it in the next card at once.
subscribe(MY_AGENTS_KEY, forgetPlaces);

/** The kept answer for this read, or null. An answer of another task counts only with no `ready` key. */
function keptFor(key: string): Held | null {
  for (const [of, { at, rows }] of kept) {
    if (Date.now() - at >= KEEP_MS) kept.delete(of);
    else if (of === key || !readyMode(rows.connections)) return rows;
  }
  return null;
}

/** Read the list for *scope*, and keep it. It throws on a failure. */
async function readPlaces(scope: PlaceScope): Promise<Held> {
  const rows: Held = (await listMyAgents(scope)) ?? { connections: [] };
  kept.set(placeScopeQuery(scope), { at: Date.now(), rows });
  return rows;
}

export interface PlacesState {
  /** The connections. A session finds its name here. `null` while the first read answers. */
  places: BlockPlace[] | null;
  /** The rows of the picker: the places, and the Claude cloud place (CLD-3b). In the ready mode, no other one. */
  picker: PickPlace[] | null;
  /** FORGE-READY: the computers of the ready mode. `null` while the server sends no `ready` key. */
  ready: ReadyPlaces | null;
  /** FORGE-READY: why no agent can start at this connection now, or null. It knows the hidden rows too. */
  leftOf: (connectionId: string | null | undefined) => PlaceLeft | null;
  /** True while the server sends the `cloud_places` key (`FORGE_PLACES_ORGS`). */
  cloudOn: boolean;
  /** True while the server says `quick_start` (`FORGE_ORGS`): a machine takes a start. */
  forgeOn: boolean;
  /** True when the member has no connection and no cloud place. */
  none: boolean;
  failed: boolean;
  reload: () => void;
}

/** One answer on the screen, with the read that it is of. */
interface Read {
  key: string;
  rows: Held;
  /** No read answered yet. A failed read after a good one keeps its rows and says nothing. */
  failed: boolean;
}

const stands = (read: Read, key: string): boolean => read.key === key || !readyMode(read.rows.connections);

/** The places for *taskId*. `reread` reads at once, gives the new places back, and throws on a failure. */
export function useAgentPlaces(
  active: boolean,
  taskId?: string,
): PlacesState & { reread: () => Promise<PlacesState> } {
  const key = placeScopeQuery(taskId ? { taskIds: [taskId] } : undefined);
  const [read, setRead] = useState<Read | null>(() => {
    const rows = keptFor(key);
    return rows && { key, rows, failed: false };
  });
  const [tick, setTick] = useState(0);
  const shown = useRef(key);
  useEffect(() => {
    shown.current = key;
  }, [key]);

  useEffect(() => {
    if (!active) return;
    let live = true;
    const show = (rows: Held) => {
      if (live) setRead((held) => (held?.key === key && held.rows === rows ? held : { key, rows, failed: false }));
    };
    const held = keptFor(key);
    if (held) show(held);
    else {
      void readPlaces(taskId ? { taskIds: [taskId] } : {})
        .then(show)
        .catch(() => {
          if (!live) return;
          setRead((last) =>
            last && !last.failed && stands(last, key) ? last : { key, rows: { connections: [] }, failed: true },
          );
        });
    }
    return () => {
      live = false;
    };
  }, [active, tick, key, taskId]);

  const reload = useCallback(() => {
    forgetPlaces();
    setTick((n) => n + 1);
  }, []);

  const reread = useCallback(async () => {
    forgetPlaces();
    const rows = await readPlaces(taskId ? { taskIds: [taskId] } : {});
    // The member can be on another task now.
    if (shown.current === key) setRead({ key, rows, failed: false });
    return placesState(rows, false, reload);
  }, [key, taskId, reload]);

  const now = read && stands(read, key) ? read : null;
  return { ...placesState(now?.rows ?? null, now?.failed ?? false, reload), reread };
}

/** What the block reads from the answer. Pure, so a test runs it. */
export function placesState(rows: Held | null, failed: boolean, reload: () => void): PlacesState {
  const picker = rows === null ? null : pickerPlaces(rows.connections, rows.cloudPlaces);
  return {
    // The picker gets no alias: its rows stay as they were (FORGE-8d-1).
    places: rows === null ? null : withAliases(placesOf(rows.connections), rows.connections),
    picker,
    ready: readyMode(rows?.connections)
      ? {
          places: (picker ?? []).filter((p): p is BlockPlace => !isCloudPlace(p)),
          notReady: notReadyPlaces(rows?.connections),
        }
      : null,
    leftOf: (id) => (id ? leftOfRow(rows?.connections.find((row) => row.id === id)) : null),
    cloudOn: rows?.cloudPlaces !== undefined,
    forgeOn: rows?.quickStart === true,
    none: rows !== null && rows.connections.length === 0 && picker?.length === 0 && !failed,
    failed,
    reload,
  };
}
