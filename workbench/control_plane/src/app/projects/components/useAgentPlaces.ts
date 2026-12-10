"use client";

/**
 * The places where the member can start an agent (FORGE-W5). ONE reader of
 * `GET /agent-access/connections` (`listMine`) for the agent block. The rules
 * that turn rows into places are in `lib/agentBlock.ts`.
 *
 * The answer is kept for a minute in memory, so a second task card opens with
 * no wait and no jump. `null` means the read has not answered.
 */

import { useCallback, useEffect, useState } from "react";

import { listMine, type AgentConnection } from "@/app/integrations/lib/agents";

import { type BlockPlace, placesOf } from "../lib/agentBlock";

const KEEP_MS = 60_000;
let kept: { at: number; rows: AgentConnection[] } | null = null;

/** Forget the kept answer. A connect in another tab, or a test, calls it. */
export function forgetPlaces(): void {
  kept = null;
}

export interface PlacesState {
  /** `null` while the first read answers. */
  places: BlockPlace[] | null;
  /** True when the member has no connection at all, of any kind. */
  none: boolean;
  failed: boolean;
  reload: () => void;
}

export function useAgentPlaces(active: boolean): PlacesState {
  const [rows, setRows] = useState<AgentConnection[] | null>(() =>
    kept && Date.now() - kept.at < KEEP_MS ? kept.rows : null,
  );
  const [failed, setFailed] = useState(false);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (!active) return;
    if (tick === 0 && kept && Date.now() - kept.at < KEEP_MS) return;
    let live = true;
    void listMine()
      .then((found) => {
        if (!live) return;
        const list = found ?? [];
        kept = { at: Date.now(), rows: list };
        setRows(list);
        setFailed(false);
      })
      .catch(() => {
        if (live) {
          setRows((held) => held ?? []);
          setFailed(true);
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

  return {
    places: rows === null ? null : placesOf(rows),
    none: rows !== null && rows.length === 0 && !failed,
    failed,
    reload,
  };
}
