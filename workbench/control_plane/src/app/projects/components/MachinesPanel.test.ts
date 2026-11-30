import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { parseAgentMachines } from "../lib/agentMachines";
import { buildLensModel } from "../lib/agentLenses";
import { BEN, fleet, mapOf, session } from "../lib/agentLensesFixtures";
import type { MachinesRead } from "../lib/useAgentMachines";
import { machineSelection, selectionNodeId, selectionNodeIds } from "./AgentDetails";
import { AgentLenses, type AgentLensesProps } from "./AgentLenses";
import { MachinesAside, MachinesBody } from "./MachinesPanel";

const NOW = Date.parse("2026-11-30T12:00:00Z");
const row = (id: string, over: Record<string, unknown> = {}) => ({
  connection_id: id,
  member_email: "ana@x.test",
  reported_at: "2026-11-30T11:59:30Z",
  offline: false,
  mem_free_mb: 4000,
  disk_free_mb: 1,
  load_1m: 1,
  sessions: 2,
  quota_state: "ok",
  leases: {},
  idle_counts: {},
  ...over,
});
const ready = (rows: unknown[]): MachinesRead => ({ kind: "ready", data: parseAgentMachines({ machines: rows })! });
const body = (read: MachinesRead, over: Record<string, unknown> = {}) =>
  renderToStaticMarkup(createElement(MachinesBody, { read, nowMs: NOW, nameOf: (e: string) => e, pickedId: null, onPick: () => {}, onRetry: () => {}, ...over }));

const FIVE = [
  row("free", { host_label: "Free box", mem_total_mb: 16000, mem_free_mb: 12000, cpu_pct: 20, disk_busy_pct: 5, room_for: 4, room_limit: "ram" }),
  row("quota", { host_label: "Quota box", mem_total_mb: 16000, mem_free_mb: 3000, cpu_pct: 75, disk_busy_pct: 10, quota_state: "near_limit", room_for: 0, room_limit: "quota" }),
  row("disk", { host_label: "Disk box", mem_total_mb: 16000, mem_free_mb: 8000, cpu_pct: 30, disk_busy_pct: 95, room_for: 0, room_limit: "disk" }),
  row("off", { host_label: "Old box", offline: true, reported_at: "2026-11-30T11:48:00Z" }),
  row("bare", {}),
];

describe("the Machines panel (MCAP-3)", () => {
  it("lists the machines in order: room first, no figure next, offline last and muted", () => {
    const out = body(ready(FIVE));
    const ids = [...out.matchAll(/data-machine-row="([^"]+)"/g)].map((m) => m[1]);
    expect(ids).toEqual(["free", "disk", "quota", "bare", "off"]);
    expect(out).toContain("Room for 4");
    expect(out).not.toContain("limited by");
    expect(out).toContain("Offline 12 min");
    expect(out).toContain('data-machine-offline=""');
  });
  it("draws three bars in the tone rule, and 'Not reported' for a figure that the box did not send", () => {
    const out = body(ready(FIVE));
    const tonesOf = (id: string) => {
      const part = out.slice(out.indexOf(`data-machine-row="${id}"`));
      const end = part.indexOf("</li>");
      return [...part.slice(0, end).matchAll(/data-machine-bar="([^"]+)" data-machine-tone="([^"]+)"/g)].map((m) => `${m[1]}:${m[2]}`);
    };
    expect(tonesOf("free")).toEqual(["CPU:ok", "RAM:ok", "Disk busy:ok"]);
    // CPU 75 warns, RAM 13000 of 16000 is 81 percent and warns, disk 10 is ok.
    expect(tonesOf("quota")).toEqual(["CPU:warning", "RAM:warning", "Disk busy:ok"]);
    // Disk 95 is critical, and critical uses the destructive tone.
    expect(tonesOf("disk")).toEqual(["CPU:ok", "RAM:ok", "Disk busy:critical"]);
    expect(tonesOf("bare")).toEqual(["CPU:none", "RAM:none", "Disk busy:none"]);
    expect(out).toContain("bg-destructive");
    expect(out).toContain("bg-warning");
    const bare = out.slice(out.indexOf('data-machine-row="bare"'));
    expect(bare.slice(0, bare.indexOf("</li>"))).toContain("Not reported");
  });
  it("shows the quota chip, with the warning tone for near_limit", () => {
    const out = body(ready(FIVE));
    expect(out).toContain("Quota near limit");
    expect(out).toContain("Quota ok");
    expect(out).toContain("bg-warning/10 text-warning");
  });
  it("shows the agent count and the owner name", () => {
    const out = body(ready([row("a", { host_label: "X", sessions: 1 })]), { nameOf: () => "Ana Rao" });
    expect(out).toContain("1 agent<");
    expect(out).toContain("Ana Rao");
  });
  it("marks the picked row, and says loading, failure and empty in plain words", () => {
    expect(body(ready(FIVE), { pickedId: "disk" })).toMatch(/data-machine-row="disk"/);
    expect(body({ kind: "error" })).toContain("The machines could not be read");
    expect(body({ kind: "loading" })).toContain('aria-busy="true"');
    expect(body(ready([]))).toContain("No machine reports yet.");
  });
});

describe("the Machines dock (MCAP-3)", () => {
  it("draws the title, the copy, a close button and the rows, with no scrim, on a screen with the dock", () => {
    const out = renderToStaticMarkup(
      createElement(MachinesAside, { read: ready(FIVE), nowMs: NOW, nameOf: (e: string) => e, pickedId: null, onPick: () => {}, onRetry: () => {}, onClose: () => {} }),
    );
    expect(out).toContain('data-agent-dock="machines"');
    expect(out).toContain("Your machines. An admin sees every machine in the organization.");
    expect(out).toContain("Close the machines");
    expect(out).toContain('data-machine-row="free"');
    expect(out).not.toContain("backdrop");
  });
});

describe("the Machines button on the map (MCAP-3)", () => {
  const lenses = (over: Partial<AgentLensesProps> = {}) =>
    renderToStaticMarkup(
      createElement(AgentLenses, { read: { kind: "ready", map: fleet() }, onOpenTask: () => {}, emptyCopy: "None.", nowMs: NOW, phone: false, viewerEmail: BEN.email, ...over }),
    );
  it("hides the button when the read answers 404 (the flag is off)", () => {
    expect(lenses({ machinesRead: { kind: "off" } })).not.toContain("data-agent-machines-button");
    expect(lenses({ machinesRead: { kind: "loading" } })).not.toContain("data-agent-machines-button");
  });
  it("shows 'Machines (n)' when the read is ready, on the desktop and on the phone", () => {
    const read = ready(FIVE);
    expect(lenses({ machinesRead: read })).toContain("Machines (5)");
    expect(lenses({ machinesRead: read, phone: true })).toContain("Machines (5)");
  });
  it("keeps the button after a failed read, with no count", () => {
    const out = lenses({ machinesRead: { kind: "error" } });
    expect(out).toContain("data-agent-machines-button");
    expect(out).not.toContain("Machines (");
  });
});

describe("a row click lights the agents of the machine (MCAP-3, rule 4)", () => {
  const map = mapOf([
    session("a1", { host: "Free box", host_kind: "computer", host_source: "reported" }),
    session("a2", { host: "Free box", host_kind: "computer", host_source: "reported" }),
    session("a3", { host: "Other", host_kind: "computer", host_source: "reported" }),
  ]);
  const model = buildLensModel(map, new Map(), { email: "ana@x.test" });
  const selection = machineSelection(model.byId.get("a1")!);
  it("lights the cards of the agents of the machine while the panel shows it", () => {
    expect([...selectionNodeIds(model, selection, true)].sort()).toEqual(["s:a1", "s:a2"]);
  });
  it("lights the agents of that member on that label, also for a padded host, and not another member", () => {
    const m2 = buildLensModel(
      mapOf([
        session("a1", { host: "Free box", host_kind: "computer", host_source: "reported" }),
        session("a2", { host: " free box ", host_kind: "computer", host_source: "reported" }),
        session("b1", { person: "ben@x.test", host: "Free box", host_kind: "computer", host_source: "reported" }),
      ]),
      new Map(),
      { email: "ana@x.test" },
    );
    const sel = machineSelection(m2.byId.get("a1")!);
    const picked = { member_email: "ana@x.test", host_label: "FREE BOX" };
    expect([...selectionNodeIds(m2, sel, true, picked)].sort()).toEqual(["s:a1", "s:a2"]);
  });
  it("lights nothing once the panel is closed, and the ring of one node stays null for a machine", () => {
    expect(selectionNodeIds(model, selection, false).size).toBe(0);
    expect(selectionNodeId(selection)).toBeNull();
  });
  it("lights the one node of another selection as before, and nothing for no selection", () => {
    expect([...selectionNodeIds(model, { kind: "session", id: "a3" }, true)]).toEqual(["s:a3"]);
    expect(selectionNodeIds(model, null, true).size).toBe(0);
  });
});


describe("a picked machine dims the other cards (MCAP-3)", () => {
  it("dims every node but the lit agents, and nothing when no machine is picked", async () => {
    const { isDimmed } = await import("./AgentGraphLens");
    const lit = new Set(["s:a1", "s:a2"]);
    expect(isDimmed("s:a3", null, lit)).toBe(true);
    expect(isDimmed("p:ana", null, lit)).toBe(true);
    expect(isDimmed("s:a1", null, lit)).toBe(false);
    expect(isDimmed("s:a3", null, new Set())).toBe(false);
    expect(isDimmed("s:a3", null, undefined)).toBe(false);
    // The hover dim still works as before.
    expect(isDimmed("s:a3", new Set(["s:a1"]), undefined)).toBe(true);
  });
});

describe("one line for each figure (MCAP-3)", () => {
  it("puts the value in the tone colour on the line of its own bar, and draws no caption below the bar", () => {
    const out = body(ready(FIVE));
    const line = (id: string, label: string) => {
      const part = out.slice(out.indexOf(`data-machine-row="${id}"`));
      const at = part.indexOf(`data-machine-bar="${label}"`);
      return part.slice(at, part.indexOf("</span></span></span>", at) + 30);
    };
    expect(line("disk", "Disk busy")).toMatch(/text-destructive[^>]*>95%|text-destructive[^>]*>94%/);
    expect(line("quota", "CPU")).toMatch(/text-warning[^>]*>75%/);
    expect(line("free", "CPU")).not.toMatch(/text-warning|text-destructive/);
    expect(line("bare", "CPU")).toContain("Not reported");
    expect(line("disk", "Disk busy")).toContain('aria-label="Disk busy"');
    expect(line("disk", "Disk busy")).toContain('aria-valuenow="95"');
    expect(out).not.toContain("text-[11px] text-muted-foreground\"><span>CPU</span>");
  });
});
