"use client";

/**
 * The places where the member can start an agent (FORGE-W5). ONE reader of
 * `GET /agent-access/connections` (`listMyAgents`) for the agent block. The rules
 * that turn rows into places are in `lib/agentBlock.ts`.
 *
 * The answer is kept for a minute in memory, so a second task card opens with
 * no wait and no jump. `null` means the read has not answered.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { MY_AGENTS_KEY, listMyAgents, type MyAgents } from "@/app/integrations/lib/agents";
import { subscribe } from "@/lib/dataCache";

import { type BlockPlace, type PickPlace, pickerPlaces, placesOf, withAliases } from "../lib/agentBlock";

/** The part of the answer that the block reads. */
type Held = Pick<MyAgents, "connections" | "cloudPlaces"> & Partial<Pick<MyAgents, "quickStart">>;

const KEEP_MS = 60_000;
let kept: { at: number; rows: Held } | null = null;

/** Forget the kept answer. A connect in another tab, or a test, calls it. */
export function forgetPlaces(): void {
  kept = null;
}

// CLD-3b: the "AI agents" page changed the list, so the kept answer is old. A
// member who adds a place there sees it in the next card at once.
subscribe(MY_AGENTS_KEY, forgetPlaces);

export interface PlacesState {
  /** The connections. A session finds its name here. `null` while the first read answers. */
  places: BlockPlace[] | null;
  /** The rows of the picker: the places, and the Claude cloud place (CLD-3b). */
  picker: PickPlace[] | null;
  /** True while the server sends the `cloud_places` key (`FORGE_PLACES_ORGS`). */
  cloudOn: boolean;
  /** True while the server says `quick_start` (`FORGE_ORGS`): a machine takes a start. */
  forgeOn: boolean;
  /** True when the member has no connection and no cloud place. */
  none: boolean;
  failed: boolean;
  reload: () => void;
}

export function useAgentPlaces(active: boolean): PlacesState {
  const [rows, setRows] = useState<Held | null>(() =>
    kept && Date.now() - kept.at < KEEP_MS ? kept.rows : null,
  );
  const [failed, setFailed] = useState(false);
  const [tick, setTick] = useState(0);
  /** True after one good read. A failed read again then keeps its rows and says nothing. */
  const good = useRef(rows !== null);

  useEffect(() => {
    if (!active) return;
    if (tick === 0 && kept && Date.now() - kept.at < KEEP_MS) return;
    let live = true;
    void listMyAgents()
      .then((found) => {
        if (!live) return;
        const list: Held = found ?? { connections: [] };
        kept = { at: Date.now(), rows: list };
        good.current = true;
        setRows(list);
        setFailed(false);
      })
      .catch(() => {
        if (live) {
          setRows((held) => held ?? { connections: [] });
          setFailed(!good.current);
        }
      });
    return () => {
      live = false;
    };
  }, [active, tick]);

  const reload = useCallback(() => {
    kept = null;
    setTick((n) => n + 1);
  }, []);

  return placesState(rows, failed, reload);
}

/** What the block reads from the answer. Pure, so a test runs it. */
export function placesState(rows: Held | null, failed: boolean, reload: () => void): PlacesState {
  const picker = rows === null ? null : pickerPlaces(rows.connections, rows.cloudPlaces);
  return {
    // The picker gets no alias: its rows stay as they were (FORGE-8d-1).
    places: rows === null ? null : withAliases(placesOf(rows.connections), rows.connections),
    picker,
    cloudOn: rows?.cloudPlaces !== undefined,
    forgeOn: rows?.quickStart === true,
    none: rows !== null && rows.connections.length === 0 && picker?.length === 0 && !failed,
    failed,
    reload,
  };
}
