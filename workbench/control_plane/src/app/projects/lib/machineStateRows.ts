/**
 * The read of the machine states (MCAP-6b, task 7142). It imports nothing,
 * because `agentMap.ts` and `agentMachines.ts` both read it, and the tree
 * imports both. The rules and the words are in `machineStates.ts`.
 */
export const MACHINE_STATES = ["active", "down", "resting", "not_in_use"] as const;
export type MachineStateWord = (typeof MACHINE_STATES)[number];

/** One machine of one person, as the gateway sends it (`MACHINE_STATE_KEYS`). */
export interface MachineState {
  person: string;
  /** Null for the agents that name no machine. */
  host: string | null;
  host_kind: string | null;
  state: MachineStateWord;
  /** `report`: the machine sends health reports. `runs`: only its agents speak for it. */
  source: "report" | "runs";
  down_since: string | null;
  silent_since: string | null;
  /** The agents that stopped with it. Zero for a machine that is not down. */
  agents: number;
  last_run_at: string | null;
  /** A person set it aside. */
  marked: boolean;
}

/** A text with a letter in it, else null. */
export const words = (v: unknown): string | null => (typeof v === "string" && v.trim() !== "" ? v : null);

/** The rows of the answer. `undefined` without a list. A bad row is left out. */
export function parseMachineStates(raw: unknown): MachineState[] | undefined {
  if (!Array.isArray(raw)) return undefined;
  const out: MachineState[] = [];
  for (const item of raw) {
    if (typeof item !== "object" || item === null) continue;
    const r = item as Record<string, unknown>;
    const person = words(r.person);
    const state = MACHINE_STATES.find((s) => s === r.state);
    if (person === null || state === undefined) continue;
    out.push({
      person,
      host: words(r.host),
      host_kind: words(r.host_kind),
      state,
      source: r.source === "report" ? "report" : "runs",
      down_since: words(r.down_since),
      silent_since: words(r.silent_since),
      agents: typeof r.agents === "number" && r.agents > 0 ? Math.floor(r.agents) : 0,
      last_run_at: words(r.last_run_at),
      marked: r.marked === true,
    });
  }
  return out;
}
