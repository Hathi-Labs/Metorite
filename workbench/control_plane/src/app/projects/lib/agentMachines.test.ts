import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it, vi } from "vitest";

import { accentForHue } from "@/lib/statusAccent";

import { type AgentMachine, cliWords, machineName, machinesButtonText, offlineWords, parseAgentMachines, quotaChip, ramUsedPct, roomWords, sortMachines, toneAccent } from "./agentMachines";
import { buildLensModel } from "./agentLenses";
import { mapOf, session } from "./agentLensesFixtures";
import { hostLabelMatches, machineTone, sessionsOfMachine } from "./agentTree";
import { readAgentMachines } from "./useAgentMachines";

const NOW = Date.parse("2026-11-30T12:00:00Z");
const ANA = "ana@x.test";

const raw = (id: string, over: Record<string, unknown> = {}) => ({
  connection_id: id,
  member_email: ANA,
  reported_at: "2026-11-30T11:59:30Z",
  offline: false,
  mem_free_mb: 8000,
  disk_free_mb: 100000,
  load_1m: 0.5,
  sessions: 2,
  sign_in_state: "signed_in",
  account_state: "ok",
  quota_state: "ok",
  ci_lane_busy: 0,
  leases: {},
  idle_counts: {},
  ...over,
});
const machine = (id: string, over: Record<string, unknown> = {}): AgentMachine => parseAgentMachines({ machines: [raw(id, over)] })!.machines[0];

describe("the label match (MCAP-3, B6)", () => {
  it("matches after a trim and a case fold, on both sides, and never on an empty side", () => {
    expect(hostLabelMatches("VJ PC", "vj pc")).toBe(true);
    expect(hostLabelMatches("  metorite-home ", "Metorite-Home")).toBe(true);
    expect(hostLabelMatches("vj pc", "vj  pc")).toBe(false);
    expect(hostLabelMatches("vj", "vj pc")).toBe(false);
    expect(hostLabelMatches(null, null)).toBe(false);
    expect(hostLabelMatches("", "  ")).toBe(false);
    expect(hostLabelMatches("box", undefined)).toBe(false);
  });
  it("agrees with the server match on each shared pair (LIMIT-1c)", () => {
    // `tests/fixtures/agent_label_pairs.json`: the R8 test of `limit_pause.limit_match_sql` reads it too.
    const path = resolve(process.cwd(), "../../tests/fixtures/agent_label_pairs.json");
    const { pairs } = JSON.parse(readFileSync(path, "utf-8")) as { pairs: { a: string; b: string; match: boolean }[] };
    expect(pairs.length).toBeGreaterThan(5);
    for (const { a, b, match } of pairs) {
      expect(hostLabelMatches(a, b), `${JSON.stringify(a)} and ${JSON.stringify(b)}`).toBe(match);
      expect(hostLabelMatches(b, a), `${JSON.stringify(b)} and ${JSON.stringify(a)}`).toBe(match);
    }
  });
  it("finds the sessions of one member on one label, and no session of another member", () => {
    const map = mapOf([
      session("a1", { host: "VJ PC", host_kind: "computer", host_source: "reported" }),
      session("a2", { host: "other", host_kind: "computer", host_source: "reported" }),
      session("b1", { person: "ben@x.test", host: "vj pc", host_kind: "computer", host_source: "reported" }),
    ]);
    const model = buildLensModel(map, new Map(), { email: ANA });
    const ids = (label: string | null, member = ANA) => sessionsOfMachine(model.sessions, { member_email: member, host_label: label }).map((s) => s.id);
    expect(ids("vj pc")).toEqual(["a1"]);
    expect(ids("vj pc", "BEN@x.test")).toEqual(["b1"]);
    expect(ids(null)).toEqual([]);
  });
});

describe("the tone rule (MCAP-3, B5 and B10)", () => {
  it("warns at 70 percent and is critical at 90 percent", () => {
    expect(machineTone(0)).toBe("ok");
    expect(machineTone(69.9)).toBe("ok");
    expect(machineTone(70)).toBe("warning");
    expect(machineTone(89.9)).toBe("warning");
    expect(machineTone(90)).toBe("critical");
    expect(machineTone(100)).toBe("critical");
    expect(machineTone(null)).toBe("ok");
    expect(machineTone(undefined)).toBe("ok");
    expect(machineTone(Number.NaN)).toBe("ok");
  });
  it("takes the amber and the red of statusAccent, and no new colour", () => {
    expect(toneAccent("warning")).toBe(accentForHue("amber"));
    expect(toneAccent("critical")).toBe(accentForHue("red"));
    expect(toneAccent("ok")).toBeNull();
    expect(accentForHue("amber").dot).toBe("bg-warning");
    expect(accentForHue("red").text).toBe("text-destructive");
  });
});

describe("the read of the machine record", () => {
  it("reads an old answer with none of the new fields as optional, null and never zero", () => {
    const m = machine("c1");
    expect(m.mem_total_mb).toBeNull();
    expect(m.cpu_pct).toBeNull();
    expect(m.host_label).toBeNull();
    expect(m.room_for).toBeNull();
    expect(ramUsedPct(m)).toBeNull();
    expect(roomWords(m)).toBe("Not reported");
    expect(machineName(m)).toBe("Machine not named");
  });
  it("reads the frozen MCAP-1 fields and the MCAP-4 fields when they come", () => {
    const m = machine("c1", { mem_total_mb: 16000, cpu_pct: 42.5, disk_busy_pct: 91, host_label: "VJ PC", os: "windows", room_for: 3, room_limit: "ram" });
    expect(m).toMatchObject({ mem_total_mb: 16000, cpu_pct: 42.5, disk_busy_pct: 91, host_label: "VJ PC", os: "windows", room_for: 3, room_limit: "ram" });
    expect(ramUsedPct(m)).toBe(50);
    // The limit word waits for B3: the row says only N.
    expect(roomWords(m)).toBe("Room for 3");
    expect(roomWords({ room_for: 0 })).toBe("Room for 0");
  });
  it("drops a row with no id and a value of the wrong type", () => {
    const out = parseAgentMachines({ machines: [raw("c1", { cpu_pct: "high", os: "beos", quota_state: "weird" }), { member_email: ANA }, null] })!;
    expect(out.machines).toHaveLength(1);
    expect(out.machines[0]).toMatchObject({ cpu_pct: null, os: null, quota_state: null });
    expect(parseAgentMachines({})).toBeNull();
    expect(parseAgentMachines(null)).toBeNull();
  });
  it("says 404 is off, any other failure is an error, and a good answer is ready", async () => {
    const answer = (status: number, body: unknown = {}) => vi.fn(async () => new Response(JSON.stringify(body), { status })) as unknown as typeof fetch;
    expect(await readAgentMachines(answer(404))).toEqual({ kind: "off" });
    expect(await readAgentMachines(answer(500))).toEqual({ kind: "error" });
    expect(await readAgentMachines(answer(200, { nope: 1 }))).toEqual({ kind: "error" });
    expect(await readAgentMachines(vi.fn(async () => Promise.reject(new Error("down"))) as unknown as typeof fetch)).toEqual({ kind: "error" });
    const ok = await readAgentMachines(answer(200, { machines: [raw("c1")], offline_after_s: 180, truncated: false }));
    expect(ok.kind).toBe("ready");
  });
});

describe("the order of the panel (MCAP-3, rule 3 and 7)", () => {
  it("puts rows with room first, most room first, then no room figure by label, then offline last", () => {
    const list = [
      machine("off", { host_label: "Alpha", offline: true, room_for: 9 }),
      machine("none-b", { host_label: "Bravo" }),
      machine("two", { host_label: "Zed", room_for: 2 }),
      machine("none-a", { host_label: "alpha-2" }),
      machine("five", { host_label: "Mid", room_for: 5 }),
      machine("two-b", { host_label: "Beta", room_for: 2 }),
    ];
    expect(sortMachines(list).map((m) => m.connection_id)).toEqual(["five", "two-b", "two", "none-a", "none-b", "off"]);
  });
  it("does not change the list it gets", () => {
    const list = [machine("b", { host_label: "B" }), machine("a", { host_label: "A" })];
    sortMachines(list);
    expect(list.map((m) => m.connection_id)).toEqual(["b", "a"]);
  });
});

describe("the words of a row", () => {
  it("says Offline with the age", () => {
    expect(offlineWords({ reported_at: "2026-11-30T11:48:00Z" }, NOW)).toBe("Offline 12 min");
    expect(offlineWords({ reported_at: "" }, NOW)).toBe("Offline");
  });
  it("takes the warning tone for near_limit and limited only", () => {
    expect(quotaChip("near_limit").warn).toBe(true);
    expect(quotaChip("limited").warn).toBe(true);
    expect(quotaChip("ok").warn).toBe(false);
    expect(quotaChip(null).text).toBe("Quota not reported");
  });
  it("counts in the button, and shows no count after a failed read", () => {
    expect(machinesButtonText(5)).toBe("Machines (5)");
    expect(machinesButtonText(null)).toBe("Machines");
  });
});

describe("the coding CLIs of the read (CLI-3a)", () => {
  it("keeps the key apart from a null, and drops an item with no key or a second one", () => {
    expect("clis" in machine("a")).toBe(false);
    expect(machine("a", { clis: null }).clis).toBeNull();
    const clis = [{ agent: "claude", version: "1.0" }, { agent: "claude", version: "2.0" }, { version: "3" }, "codex", { agent: "gemini", version: 4 }];
    expect(machine("a", { clis }).clis).toEqual([
      { agent: "claude", version: "1.0" },
      { agent: "gemini", version: null },
    ]);
  });

  it("keeps a needs_update of the right shape only (CLI-4a)", () => {
    const parsed = (needs_update: unknown) =>
      machine("a", { clis: [{ agent: "claude", version: "2.1.300", needs_update }] }).clis?.[0];
    expect(parsed("2.1.326")).toEqual({ agent: "claude", version: "2.1.300", needs_update: "2.1.326" });
    expect(parsed("unknown")).toEqual({ agent: "claude", version: "2.1.300", needs_update: "unknown" });
    for (const bad of [undefined, null, "", "2.1", "soon", "2.1.326\n", 5, "1234567.0.0"]) {
      expect(parsed(bad)).toEqual({ agent: "claude", version: "2.1.300" });
    }
  });

  it("says the needed version, or only that an update is needed (CLI-4a)", () => {
    const cli = { agent: "claude", version: "2.1.300" };
    expect(cliWords(cli)).toBe("Claude Code 2.1.300");
    expect(cliWords({ ...cli, needs_update: "2.1.326" })).toBe("Claude Code 2.1.300. Needs an update: 2.1.326 or newer.");
    expect(cliWords({ ...cli, needs_update: "unknown" })).toBe("Claude Code 2.1.300. Needs an update.");
    expect(cliWords({ ...cli, version: null, needs_update: "unknown" })).toBe("Claude Code, version not reported. Needs an update.");
  });
});
