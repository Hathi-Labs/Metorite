/**
 * CRX 9c (task 6151, crm_complete.md §15): the targets. The settings card, the
 * Home tiles and the column of "By owner". Nothing here decides who reads a
 * line or computes a number: the server does. These tests hold the words, the
 * gate of the section and the shapes that each screen draws.
 */

import { readFileSync } from "node:fs";
import { join } from "node:path";

import { createElement, type ComponentProps } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { visibleSections } from "../lib/settingsSections";
import {
  NO_TARGET,
  apartText,
  homeTargetTiles,
  ownerTargetCell,
  parseAmount,
  periodLabel,
  pipelineOptions,
  setSpec,
  shiftPeriod,
  targetSentence,
  whoOptions,
  whoText,
  type HomeTargets,
  type TargetLine,
  type TargetsBody,
} from "../lib/targets";
import { TargetsView } from "./TargetsCard";

const read = (path: string) => readFileSync(join(__dirname, path), "utf-8");
const money = (amount: number | null | undefined, currency = "INR") =>
  `${currency === "INR" ? "₹" : `${currency} `}${amount ?? 0}`;

const company: TargetLine = {
  id: "t1", owner_email: null, pipeline_id: null, currency: "INR", amount: 500000,
  won_amount: 310000, won_deals: 4, percent: 62, apart: [],
};
const asha: TargetLine = {
  ...company, id: "t2", owner_email: "asha@x.test", owner_name: "Asha", amount: 100000,
  won_amount: 0, won_deals: 0, percent: 0,
};
const body = (lines: TargetLine[], canEdit = true): TargetsBody => ({
  period: "month", start: "2026-12-01", end: "2026-12-31", zone: "UTC", today: "2026-12-12",
  can_edit: canEdit, lines,
});
const none = vi.fn();
const mark = { phase: "idle" as const, pending: false, error: null };
const html = (more: Partial<ComponentProps<typeof TargetsView>> = {}) =>
  renderToStaticMarkup(
    createElement(TargetsView, {
      body: body([company, asha]), period: "month", error: null, onRetry: none, busy: false, money,
      whos: whoOptions([{ email: "Asha@X.test", name: "Asha", member: true }]),
      pipelines: pipelineOptions(null), mark: mark as never,
      handlers: { onPeriod: none, onShift: none, onSet: none }, ...more,
    }),
  );
const ids = (ctx: Parameters<typeof visibleSections>[0]) => visibleSections(ctx).map((s) => s.id);

describe("who opens the section", () => {
  it("is an admin of a Native CRM with the flag, and nobody else", () => {
    const on = { isAdmin: true, mode: "native" as const, targets: true };
    expect(ids(on)).toContain("targets");
    expect(ids({ ...on, targets: undefined })).not.toContain("targets");
    expect(ids({ ...on, isAdmin: false })).not.toContain("targets");
    expect(ids({ ...on, mode: "mirror" })).not.toContain("targets");
    expect(read("../page.tsx")).toContain("targets: targetsFlag,");
    expect(read("../lib/useCrmMode.ts")).toContain("?.targets === true");
  });
});

describe("the words", () => {
  it("names a period, a person and the money of one currency", () => {
    expect(periodLabel("month", "2026-12-01")).toBe("December 2026");
    expect(periodLabel("quarter", "2026-10-01")).toBe("Q4 2026");
    expect(shiftPeriod("month", "2026-12-01", 1)).toBe("2027-01-01");
    expect(shiftPeriod("quarter", "2026-01-01", -1)).toBe("2025-10-01");
    expect(whoText(company)).toBe("Company");
    expect(whoText(asha)).toBe("Asha");
    expect(targetSentence(company, money)).toBe("62% of target, ₹310000 of ₹500000");
    expect(apartText(company, money)).toBeNull();
    expect(apartText({ apart: [{ currency: "USD", amount: 5300, deals: 2 }] }, money)).toBe(
      "Also won USD 5300 in USD, not counted.",
    );
  });

  it("reads an amount, and an empty box clears", () => {
    expect(parseAmount("5,00,000")).toBe(500000);
    expect(parseAmount(" 1200.5 ")).toBe(1200.5);
    expect(parseAmount("")).toBeNull();
    for (const bad of ["-5", "1.234", "abc", "1e9"]) expect(parseAmount(bad)).toBe("bad");
  });

  it("offers the company, then each active member once", () => {
    const options = whoOptions([
      { email: "Asha@X.test", name: "Asha", member: true },
      { email: "asha@x.test", name: "Asha", member: true },
      { email: "gone@x.test", name: null, member: false },
    ]);
    expect(options).toEqual([{ value: "", label: "Company" }, { value: "asha@x.test", label: "Asha" }]);
  });
});

describe("the settings card", () => {
  it("draws each line with its percent, and a form to set one", () => {
    const page = html();
    expect(page).toContain("December 2026");
    expect(page).toContain("62% of target, ₹310000 of ₹500000");
    expect(page).toContain('aria-valuenow="62"');
    // A target with no win reads 0%, with its line.
    expect(page).toContain("0% of target, ₹0 of ₹100000");
    expect(page).toContain("Set target");
    expect(page).toContain("All pipelines");
  });

  it("says that a period has no target, and never 0%", () => {
    const page = html({ body: body([]) });
    expect(page).toContain("No target in this period.");
    expect(page).not.toContain("0%");
  });

  it("says what it reads, and why a read failed", () => {
    expect(html({ body: undefined })).toContain("Loading the targets…");
    expect(html({ body: undefined, error: "The connection dropped." })).toContain("The connection dropped.");
  });

  it("writes through one route, and Undo puts the amount of before back", async () => {
    const put = vi.fn(async () => body([]));
    const key = { period: "month" as const, start: "2026-12-01", owner_email: null, pipeline_id: null, currency: "INR" };
    const spec = setSpec(put, key, 700, 500, "Company");
    await spec.write();
    const undo = typeof spec.undo === "function" ? spec.undo(undefined) : spec.undo;
    expect(undo?.label).toBe("changed the target of December 2026 for Company");
    await undo?.undo();
    expect(put.mock.calls).toEqual([[key, 700], [key, 500]]);
    const made = setSpec(put, key, 700, null, "Company");
    const back = typeof made.undo === "function" ? made.undo(undefined) : made.undo;
    expect(back?.label).toBe("set the target of December 2026 for Company");
    await back?.undo();
    expect(put).toHaveBeenLastCalledWith(key, null);
  });
});

describe("the CRM Home", () => {
  const home = (month: TargetLine[], quarter: TargetLine[] = []): HomeTargets => ({
    month_start: "2026-12-01", quarter_start: "2026-10-01", month, quarter,
  });

  it("draws no tile without the key, as before the flag", () => {
    expect(homeTargetTiles(undefined, money)).toEqual([]);
  });

  it("shows the company target of this month, and mine when I have one", () => {
    const tiles = homeTargetTiles(home([company, asha]), money);
    expect(tiles).toEqual([
      { key: "target", label: "Company target", value: "62%", unit: "₹310000 of ₹500000, this month", icon: "Target" },
      { key: "my-target", label: "My target", value: "0%", unit: "₹0 of ₹100000, this month", icon: "Target" },
    ]);
  });

  it("takes the quarter when the month has no target, and says No target, never 0%", () => {
    expect(homeTargetTiles(home([], [company]), money)[0].unit).toBe("₹310000 of ₹500000, this quarter");
    const empty = homeTargetTiles(home([]), money);
    expect(empty).toEqual([{ key: "target", label: "Company target", value: NO_TARGET, unit: "this month", icon: "Target" }]);
  });
});

describe("the column of By owner", () => {
  it("shows the line of the row, No target, or nothing that a member may not read", () => {
    const admin = body([asha], true);
    expect(ownerTargetCell(admin, "asha@x.test", "INR", "boss@x.test", money)).toEqual({ text: "0% of ₹100000", percent: 0 });
    expect(ownerTargetCell(admin, "ravi@x.test", "INR", "boss@x.test", money)?.text).toBe(NO_TARGET);
    const member = body([company], false);
    expect(ownerTargetCell(member, "Asha@X.test ", "INR", "asha@x.test", money)?.text).toBe(NO_TARGET);
    expect(ownerTargetCell(member, "ravi@x.test", "INR", "asha@x.test", money)).toMatchObject({ text: "—" });
    expect(ownerTargetCell(member, null, "INR", "asha@x.test", money)).toBeNull();
    expect(ownerTargetCell(null, "asha@x.test", "INR", "asha@x.test", money)).toBeNull();
  });

  it("keeps the four columns of before while the flag is off", () => {
    const source = read("./Reports.tsx");
    expect(source).toContain('{targets && <th className="pb-2 text-right font-normal">Target</th>}');
    expect(read("../page.tsx")).toContain("targets={targetsFlag ? monthTargets : null}");
  });
});
