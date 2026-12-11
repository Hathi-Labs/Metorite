// The stages of one pipeline (CRM-M3c, task 2042).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import SaveMark from "@/components/ui/SaveMark";
import { CrmError } from "../lib/api";
import { orderLanes, orderStageList } from "../lib/board";
import { changeLines, type ChangeRow } from "../lib/changeHistory";
import { ownOrder, placesOf } from "../lib/pipelines";
import {
  canTryAgain,
  NEW_STAGE_OPTION,
  pipelineOrderSpec,
  pipelineRows,
  stageAddBody,
  stageChoices,
  stageRemovalSpec,
  stageValuesError,
  stageValuesPatch,
  type StageDraft,
} from "../lib/pipelineStages";
import type { DealPipeline, Status } from "../lib/types";

const status = (id: string, position: number, more: Partial<Status> = {}): Status => ({
  id, name: id, color: "gray", position, type: "open", is_default: false, probability: 50,
  required_fields: [], max_dwell_days: null, hidden: false, ...more,
});
const ALL = [
  status("a", 0), status("b", 10), status("c", 20), status("w", 30, { type: "won", probability: 100 }),
  status("h", 40, { hidden: true }),
];
const pipeline = (id: string, ids: string[], more: Partial<DealPipeline> = {}): DealPipeline => ({
  id, name: id, is_default: false, position: 1,
  stages: ids.map((s, i) => ({ id: s, name: s, position: i, type: s === "w" ? "won" : "open", probability: s === "w" ? 100 : 20 })),
  ...more,
});
const SALES = pipeline("Sales", ["a", "b", "c", "w"], { is_default: true, position: 0 });
const RENEW = pipeline("Renewals", ["c", "a", "w"]);
const lanes = ALL.map((s) => ({ status: s, pipeline_position: null }));
const ids = (rows: { status: Status }[]) => rows.map((r) => r.status.id);
const draft = (more: Partial<StageDraft> = {}): StageDraft => ({
  pick: NEW_STAGE_OPTION, name: "Visit", type: "open", probability: 0, max_dwell_days: null, ...more,
});

describe("the own order of a Native pipeline", () => {
  it("shows the pipeline's order with the flag on, then the other lanes, a hidden one last", () => {
    expect(ids(orderLanes(lanes, "native", placesOf([SALES, RENEW], "Renewals", true)))).toEqual(["c", "a", "w", "b", "h"]);
    expect(orderStageList("deals", ALL, "native", placesOf([SALES, RENEW], "Renewals", true)).map((s) => s.id)).toEqual(["c", "a", "w", "b", "h"]);
  });
  it("keeps the order of the CRM with the flag off, and the leads never change", () => {
    expect(ids(orderLanes(lanes, "native", placesOf([SALES, RENEW], "Renewals")))).toEqual(["a", "b", "c", "w", "h"]);
    expect(orderStageList("leads", ALL, "native", placesOf([SALES, RENEW], "Renewals", true)).map((s) => s.id)).toEqual(["a", "b", "c", "w", "h"]);
  });
  it("needs two pipelines and the flag", () => {
    expect(ownOrder(true, [SALES, RENEW])).toBe(true);
    expect(ownOrder(false, [SALES, RENEW])).toBe(false);
    expect(ownOrder(true, [SALES])).toBe(false);
    expect(ownOrder(true, null)).toBe(false);
  });
  it("never lets a raw place of the board payload rule", () => {
    const stale = lanes.map((l, i) => ({ ...l, pipeline_position: 9 - i }));
    expect(ids(orderLanes(stale, "native", placesOf([SALES, RENEW], "Sales", true)))).toEqual(["a", "b", "c", "w", "h"]);
  });
});

describe("the rows of the card", () => {
  it("are the board of the pipeline, with its own values", () => {
    const rows = pipelineRows(RENEW, ALL, null);
    expect(rows.map((r) => [r.id, r.probability])).toEqual([["c", 20], ["a", 20], ["w", 100]]);
    expect(pipelineRows(RENEW, ALL, ["w", "c", "a"]).map((r) => r.id)).toEqual(["w", "c", "a"]);
    // A stage that the stage read does not hold yet still shows.
    expect(pipelineRows(RENEW, [], null).map((r) => r.name)).toEqual(["c", "a", "w"]);
  });
  it("offers the stages that the pipeline lacks, and no hidden one", () => {
    expect(stageChoices(RENEW, ALL)).toEqual([{ value: "b", label: "b" }]);
  });
});

describe("the bodies", () => {
  it("adds a new stage by its name, and a known one by its id", () => {
    expect(stageAddBody(draft({ name: " Visit ", probability: 30, max_dwell_days: 4 }), ALL)).toEqual({
      name: "Visit", type: "open", probability: 30, max_dwell_days: 4,
    });
    expect(stageAddBody(draft({ pick: "b", probability: 50 }), ALL)).toEqual({ status_id: "b" });
    expect(stageAddBody(draft({ pick: "b", probability: 10 }), ALL)).toEqual({ status_id: "b", probability: 10 });
    expect(stageAddBody(draft({ type: "won", probability: 100 }), ALL)).toEqual({ name: "Visit", type: "won" });
  });
  it("sends what changed only", () => {
    expect(stageValuesPatch(ALL[0], draft({ probability: 50 }))).toEqual({});
    expect(stageValuesPatch(ALL[0], draft({ probability: 60, max_dwell_days: 3 }))).toEqual({ probability: 60, max_dwell_days: 3 });
    expect(stageValuesPatch(ALL[3], draft({ probability: 5 }))).toEqual({});
  });
  it("refuses in words", () => {
    expect(stageValuesError(draft({ name: " " }), true)).toMatch(/needs a name/);
    expect(stageValuesError(draft({ name: "" }), false)).toBeNull();
    expect(stageValuesError(draft({ probability: 101 }), true)).toMatch(/outside 0-100/);
  });
});

describe("the save of a move", () => {
  it("sends the order the admin saw, and Undo puts it back", async () => {
    const orderPipelineStages = vi.fn(async () => undefined);
    const spec = pipelineOrderSpec({
      api: { orderPipelineStages }, write: async (work) => { await work(); }, pipeline: RENEW, after: ["a", "c", "w"],
    });
    await spec.write();
    expect(orderPipelineStages).toHaveBeenLastCalledWith("Renewals", ["a", "c", "w"], ["c", "a", "w"]);
    const entry = typeof spec.undo === "function" ? spec.undo(undefined) : spec.undo;
    await entry?.undo();
    // Each sends the order that it replaces, so a later move of another admin wins.
    expect(orderPipelineStages).toHaveBeenLastCalledWith("Renewals", ["c", "a", "w"], ["a", "c", "w"]);
    await entry?.redo?.();
    expect(orderPipelineStages).toHaveBeenLastCalledWith("Renewals", ["a", "c", "w"], ["c", "a", "w"]);
  });
  it("removes a stage, and Undo puts it back at its place with its values", async () => {
    const api = { addPipelineStage: vi.fn(async () => undefined), removePipelineStage: vi.fn(async () => undefined) };
    const spec = stageRemovalSpec({ api, write: async (work) => { await work(); }, pipeline: RENEW, stageId: "a" });
    await spec.write();
    expect(api.removePipelineStage).toHaveBeenLastCalledWith("Renewals", "a");
    const entry = typeof spec.undo === "function" ? spec.undo(undefined) : spec.undo;
    await entry?.undo();
    expect(api.addPipelineStage).toHaveBeenLastCalledWith("Renewals", { status_id: "a", position: 1, probability: 20 });
    const won = stageRemovalSpec({ api, write: async (work) => { await work(); }, pipeline: RENEW, stageId: "w" });
    const back = typeof won.undo === "function" ? won.undo(undefined) : won.undo;
    await back?.undo();
    expect(api.addPipelineStage).toHaveBeenLastCalledWith("Renewals", { status_id: "w", position: 2 });
  });
  it("offers no Try again on a refusal that stays", () => {
    const refusal = (status: number, code?: string) => Object.assign(new CrmError("No.", status), { code });
    expect(canTryAgain(refusal(409, "stage_in_use"))).toBe(false);
    expect(canTryAgain(refusal(409, "try_again"))).toBe(true);
    expect(canTryAgain(refusal(500))).toBe(true);
    const mark = { phase: "failed" as const, pending: false, error: "It holds 2 deals.", saved: false, canUndo: false };
    expect(renderToStaticMarkup(createElement(SaveMark, { action: { ...mark, retry: null } }))).not.toContain("Try again");
    expect(renderToStaticMarkup(createElement(SaveMark, { action: mark }))).toContain("Try again");
  });
});

describe("the wiring", () => {
  const read = (path: string) => readFileSync(join(__dirname, path), "utf8");
  it("shows the editor only to an admin on the flag, and the note stays for the rest", () => {
    expect(read("../page.tsx")).toMatch(/ctx\.isAdmin && stageEdit && pipelines\s*\?/);
    const settings = read("PipelineSettings.tsx");
    expect(settings).toContain("several && stageEditor && showAdminCards ?");
    expect(settings).toContain("note={SEVERAL_PIPELINES_NOTE}");
  });
  it("shows the order of a change in Change history", () => {
    const row = { action: "change", before: { order: ["A", "B"], places: { x: 1 } }, after: { order: ["B", "A"], places: { x: 0 } } };
    expect(changeLines(row as unknown as ChangeRow)).toEqual([{ key: "order", label: "Order", before: "A, B", after: "B, A" }]);
  });
});
