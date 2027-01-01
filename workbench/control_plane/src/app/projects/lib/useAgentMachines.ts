"use client";

/**
 * The read of the machine record for the Agents map (MCAP-3, task 4490).
 * MCAP-2 (the hover card of the host chip) reuses this hook.
 *
 * A 404 means `AGENT_BOX_HEALTH_ORGS` is off for the organization. The kind is
 * "off", and the map hides every machine part with no error. Any other failure
 * is "error", and the map shows its calm failure line.
 *
 * LIMIT-1c (task 4704): the read repeats while the tab shows, so a limit badge
 * appears and clears with no reload. It repeats only on a sign that the server
 * speaks of limits: a row with the `limits` key, or a map answer with the
 * `paused_limit` key (`limitsOn`). The map sign covers a first read that failed
 * and an organization whose first box did not report yet. The server leaves
 * both keys out while `AGENT_LIMIT_ALERTS_ORGS` is off, so a dark organization
 * gets no extra request. A disabled read keeps no record, so no old limit comes
 * back.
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

/** How often the hook reads the record again. A box reports once a minute or less. */
export const MACHINES_REREAD_MS = 60_000;

/**
 * The answer that stands after a new read. A failed read keeps the rows of the
 * last good one, with no limit: an old limit is unknown, and unknown shows no
 * badge (§3.12.20 rule 6).
 */
export function afterRead(prev: MachinesRead, next: MachinesRead): MachinesRead {
  if (next.kind !== "error" || prev.kind !== "ready") return next;
  const machines = prev.data.machines.map((m) => ("limits" in m ? { ...m, limits: null } : m));
  return { kind: "ready", data: { ...prev.data, machines } };
}

/** True when the server speaks of limits (a `limits` key on a row) or of machine states (MCAP-6). `states: null` is a failed read of the states, so it reads again too. */
export function readsAgain(read: MachinesRead): boolean {
  return read.kind === "ready" && (read.data.states !== undefined || read.data.machines.some((m) => "limits" in m));
}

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

/**
 * The machine read, and `reload` to read it again. Off by default with
 * `enabled` false. While `limitsOn` or `readsAgain` holds, it reads again each
 * `MACHINES_REREAD_MS`. A 404 ("off") never repeats.
 */
export function useAgentMachines(enabled = true, limitsOn = false): { read: MachinesRead; reload: () => void } {
  const [read, setRead] = useState<MachinesRead>({ kind: "loading" });
  const [tick, setTick] = useState(0);
  // A disabled read drops its answer at once. The next enable starts from "loading".
  if (!enabled && read.kind !== "loading") setRead({ kind: "loading" });
  useEffect(() => {
    if (!enabled) return undefined;
    let live = true;
    void readAgentMachines().then((next) => {
      if (live) setRead((prev) => afterRead(prev, next));
    });
    return () => {
      live = false;
    };
  }, [enabled, tick]);
  const reload = useCallback(() => setTick((n) => n + 1), []);
  const repeats = enabled && read.kind !== "off" && (limitsOn || readsAgain(read));
  useEffect(() => {
    if (!repeats) return undefined;
    const timer = window.setInterval(() => {
      if (document.visibilityState !== "hidden") reload();
    }, MACHINES_REREAD_MS);
    return () => window.clearInterval(timer);
  }, [repeats, reload]);
  return { read, reload };
}
