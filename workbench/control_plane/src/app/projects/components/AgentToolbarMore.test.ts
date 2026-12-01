/**
 * AMR-21b (task 4744): the Agents toolbar keeps one row with the Machines
 * button on. The runner has no DOM, so this file pins the content of the "More"
 * menu, its place in the row, and the classes that hold the width budget. The
 * real row count is measured in the browser (the capture rig of the task).
 */
import { readFileSync } from "node:fs";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { BEN, fleet } from "../lib/agentLensesFixtures";
import { type MachinesRead } from "../lib/useAgentMachines";
import { AgentLenses, type AgentLensesProps, LAYOUT_WORD, MODE_WORD } from "./AgentLenses";
import {
  FOLDS_INLINE,
  MORE_HIDDEN_FROM,
  MORE_LABEL,
  MORE_TIP,
  TIGHT_PAD,
  moreMenuItems,
} from "./AgentToolbarMore";

const NOW = Date.parse("2026-11-26T12:00:00Z");
const READY: MachinesRead = {
  kind: "ready",
  data: {
    machines: [
      {
        connection_id: "c1",
        member_email: BEN.email,
        reported_at: "2026-11-26T11:59:00Z",
        offline: false,
        mem_free_mb: null,
        disk_free_mb: null,
        load_1m: null,
        sessions: null,
        sign_in_state: null,
        account_state: null,
        quota_state: null,
        ci_lane_busy: null,
        leases: {},
        idle_counts: {},
        host_label: "box",
      },
    ],
    offline_after_s: 180,
    truncated: false,
  },
};
const lenses = (over: Partial<AgentLensesProps> = {}) =>
  renderToStaticMarkup(
    createElement(AgentLenses, {
      read: { kind: "ready", map: fleet() },
      onOpenTask: () => {},
      emptyCopy: "Nothing here.",
      nowMs: NOW,
      phone: false,
      viewerEmail: BEN.email,
      machinesRead: READY,
      initialMode: "all",
      ...over,
    }),
  );
const toolbar = (out: string) => out.slice(out.indexOf('role="toolbar"'), out.indexOf('data-agent-program="map"'));

describe("the View options menu holds the three controls that leave the row (AMR-21b)", () => {
  const calls: string[] = [];
  const acts = (byMachine: boolean) => ({
    byMachine,
    onByMachine: (next: boolean) => calls.push(`group:${next}`),
    onCollapseAll: () => calls.push("collapse"),
    onExpandAll: () => calls.push("expand"),
  });

  it("lists Collapse all, Expand all and Group by machine, in the order of the row", () => {
    const items = moreMenuItems(acts(false));
    const labels = items.flatMap((i) => (i.kind === "item" ? [i.label] : []));
    expect(labels).toEqual(["Collapse all", "Expand all", "Group by machine"]);
    expect(items.map((i) => i.kind)).toEqual(["item", "item", "sep", "item"]);
  });

  it("runs the same acts as the controls of the row", () => {
    const items = moreMenuItems(acts(false));
    for (const i of items) if (i.kind === "item") i.onSelect();
    expect(calls).toEqual(["collapse", "expand", "group:true"]);
  });

  it("shows Group by machine as a checked item when it is on, and turns it off", () => {
    calls.length = 0;
    const on = moreMenuItems(acts(true)).find((i) => i.kind === "item" && i.label === "Group by machine");
    expect(on).toMatchObject({ checked: true });
    if (on?.kind === "item") on.onSelect();
    expect(calls).toEqual(["group:false"]);
    const off = moreMenuItems(acts(false)).find((i) => i.kind === "item" && i.label === "Group by machine");
    expect(off).toMatchObject({ checked: false });
  });

  it("gives the Collapse and Expand items no check, so they read as actions", () => {
    const first = moreMenuItems(acts(false))[0];
    expect(first.kind === "item" && first.checked).toBeUndefined();
  });
});

describe("the toolbar row of the Machines button (AMR-21b, rule 5)", () => {
  const bar = toolbar(lenses());

  it("draws the View options button between the layout switch and the Machines button, hidden from 56 rem", () => {
    expect(bar).toContain(`aria-label="${MORE_LABEL}"`);
    expect(bar).toContain(`title="${MORE_TIP}"`);
    expect(bar).toContain('aria-haspopup="menu"');
    expect(bar.indexOf("data-agent-layout-switch")).toBeLessThan(bar.indexOf("data-agent-toolbar-more"));
    expect(bar.indexOf("data-agent-toolbar-more")).toBeLessThan(bar.indexOf("data-agent-machines-button"));
    expect(MORE_HIDDEN_FROM).toBe("@min-[56rem]:hidden");
    expect(bar).toContain(`flex shrink-0 ${MORE_HIDDEN_FROM}`);
  });

  it("keeps the folds and the machine switch in the row from 56 rem, and draws nothing for them below", () => {
    expect(FOLDS_INLINE).toBe("hidden @min-[56rem]:flex");
    expect(bar).toContain(`aria-label="Folds of the map" class="${FOLDS_INLINE} `);
    expect(bar).toContain(`<label class="${FOLDS_INLINE} `);
  });

  it("keeps the order of the row: the View options menu stands where the folds stand, before Find", () => {
    const at = (needle: string) => bar.indexOf(needle);
    expect(at('aria-label="Agents shown"')).toBeLessThan(at("data-agent-layout-switch"));
    expect(at("data-agent-layout-switch")).toBeLessThan(at('aria-label="Folds of the map"'));
    expect(at('aria-label="Folds of the map"')).toBeLessThan(at("data-agent-toolbar-more"));
    expect(at("data-agent-machines-button")).toBeLessThan(at('aria-label="Find a session, task or subagent"'));
  });

  it("shows the icon alone below 80 rem for Machines, and below 46 rem for the other words", () => {
    expect(LAYOUT_WORD).toBe("@max-[80rem]:sr-only");
    expect(MODE_WORD).toBe("@max-[46rem]:sr-only");
    expect(bar).toContain(`<span class="${LAYOUT_WORD}">Machines</span>`);
    expect(bar).toContain(`<span class="${LAYOUT_WORD}">Collapse all</span>`);
    expect(bar).toContain(`<span class="${LAYOUT_WORD}">Expand all</span>`);
    expect(bar).toContain(`<span class="${MODE_WORD}">Active</span>`);
    // The name and the tip of the Machines button keep the word and the count.
    expect(bar).toMatch(/aria-label="Machines \(1\)"[^>]*title="Machines \(1\)"|title="Machines \(1\)"[^>]*aria-label="Machines \(1\)"/);
  });

  it("narrows the padding of the row buttons below 46 rem, for the classic and the glass look", () => {
    expect(TIGHT_PAD).toBe("@max-[46rem]:px-1.5 glass:@max-[46rem]:px-1.5");
    // Machines, the two switches and the Needs you button take it.
    const source = readFileSync(new URL("./AgentLenses.tsx", import.meta.url), "utf-8");
    expect(source.match(/buttonClass=\{TIGHT_PAD\}/g)).toHaveLength(2);
    expect(source).toContain("className={TIGHT_PAD}");
    expect(bar).toContain("@max-[46rem]:px-1.5");
  });

  it("narrows People below 46 rem and gives Find the room that is left, not less than 4 rem", () => {
    const source = readFileSync(new URL("./AgentLenses.tsx", import.meta.url), "utf-8");
    expect(source).toContain('widthClass="w-36 @max-[46rem]:w-24 @max-[24rem]:w-20"');
    expect(source).toContain('className="min-w-16 max-w-64 flex-1 basis-16"');
  });

  it("draws no View options button under Active, where no fold applies, and none on the phone", () => {
    expect(toolbar(lenses({ initialMode: "active" }))).not.toContain("data-agent-toolbar-more");
    expect(lenses({ phone: true })).not.toContain("data-agent-toolbar-more");
  });

  it("keeps the folds in the row even when the Machines read is off", () => {
    const off = toolbar(lenses({ machinesRead: { kind: "off" } }));
    expect(off).toContain("data-agent-toolbar-more");
    expect(off).not.toContain("data-agent-machines-button");
  });
});
