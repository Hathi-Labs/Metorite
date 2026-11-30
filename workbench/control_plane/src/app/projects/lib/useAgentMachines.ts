"use client";

/**
 * The read of the machine record for the Agents map (MCAP-3, task 4490).
 * MCAP-2 (the hover card of the host chip) reuses this hook.
 *
 * A 404 means `AGENT_BOX_HEALTH_ORGS` is off for the organization. The kind is
 * "off", and the map hides every machine part with no error. Any other failure
 * is "error", and the map shows its calm failure line.
 */
import { useCallback, useEffect, useState } from "react";

import { type AgentMachines, parseAgentMachines } from "./agentMachines";

export type MachinesRead =
  | { kind: "loading" }
  | { kind: "off" }
  | { kind: "error" }
  | { kind: "ready"; data: AgentMachines };

/** The proxy route. Same origin: the Next server holds the session. */
export const MACHINES_URL = "/api/agent-machines";

/** Reads once. A 404 is "off". A failure, an odd answer or a thrown fetch is "error". */
export async function readAgentMachines(fetcher: typeof fetch = fetch): Promise<MachinesRead> {
  try {
    const res = await fetcher(MACHINES_URL, { cache: "no-store" });
    if (res.status === 404) return { kind: "off" };
    if (!res.ok) return { kind: "error" };
    const data = parseAgentMachines(await res.json());
    return data ? { kind: "ready", data } : { kind: "error" };
  } catch {
    return { kind: "error" };
  }
}

/** The machine read, and `reload` to read it again. Off by default with `enabled` false. */
export function useAgentMachines(enabled = true): { read: MachinesRead; reload: () => void } {
  const [read, setRead] = useState<MachinesRead>({ kind: "loading" });
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (!enabled) return undefined;
    let live = true;
    void readAgentMachines().then((next) => {
      if (live) setRead(next);
    });
    return () => {
      live = false;
    };
  }, [enabled, tick]);
  const reload = useCallback(() => setTick((n) => n + 1), []);
  return { read, reload };
}
