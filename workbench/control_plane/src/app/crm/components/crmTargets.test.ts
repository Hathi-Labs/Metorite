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

import { failureWords } from "@/lib/failureWords";

import { CrmError } from "../lib/api";
import { visibleSections } from "../lib/settingsSections";
import {
  NO_TARGET,
  ONE_PIPELINE_TIP,
  TARGETS_FAILED,
  apartText,
  homeTargetWords,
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
  type MonthTargets,
  type TargetCalls,
  type TargetLine,
  type TargetsBody,
  undoTarget,
} from "../lib/targets";
import type { CrmReports } from "../lib/types";
import Reports from "./Reports";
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
    // N4: the currency shows once.
    expect(apartText({ apart: [{ currency: "USD", amount: 5300, deals: 2 }] }, money)).toBe(
      "Also won USD 5300, not counted.",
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

  // S1 and N5: the write sends the amount that the screen read. The Undo is the
  // one Undo of the Change history for the row that the write logged, and its
  // label says what the server did.
  const key = { period: "month" as const, start: "2026-12-01", owner_email: null, pipeline_id: null, currency: "INR" };
  const wrote = (change_id: string | null, action: TargetsBody["action"]) => ({ ...body([]), change_id, action });
  const calls = (answers: TargetsBody[]) => {
    const put = vi.fn<TargetCalls["put"]>(async () => answers.shift() ?? body([]));
    const undo = vi.fn<TargetCalls["undo"]>(async () => undefined);
    return { put, undo };
  };
  const entryOf = async (spec: ReturnType<typeof setSpec>) => {
    const done = await spec.write();
    return typeof spec.undo === "function" ? spec.undo(done) : spec.undo;
  };

  it("sends the amount it read, and undoes the row that the write logged", async () => {
    const api = calls([wrote("c1", "change"), wrote("c2", "change")]);
    const entry = await entryOf(setSpec(api, key, 700, 500, "Company"));
    expect(api.put).toHaveBeenCalledWith(key, 700, 500);
    expect(entry?.label).toBe("changed the target of December 2026 for Company");
    await entry?.undo();
    expect(api.undo).toHaveBeenLastCalledWith("c1");
    // Redo writes again with the same amount of before, and the next Undo takes its row.
    await entry?.redo();
    expect(api.put).toHaveBeenLastCalledWith(key, 700, 500);
    await entry?.undo();
    expect(api.undo).toHaveBeenLastCalledWith("c2");
    // It never writes the amount of before as a blind PUT.
    expect(api.put.mock.calls.every((c) => c[1] === 700)).toBe(true);
  });

  it("labels the Undo with what the server did, and offers none when nothing changed", async () => {
    for (const [action, verb] of [["create", "set"], ["change", "changed"], ["delete", "cleared"]] as const) {
      const entry = await entryOf(setSpec(calls([wrote("c", action)]), key, 0, 500, "Company"));
      expect(entry?.label).toBe(`${verb} the target of December 2026 for Company`);
    }
    // Typing 0 on a target that the server holds is a clear, so the label says cleared.
    const zero = await entryOf(setSpec(calls([wrote("c", "delete")]), key, 0, 500, "Company"));
    expect(zero?.label.startsWith("cleared")).toBe(true);
    expect(await entryOf(setSpec(calls([wrote(null, null)]), key, 0, null, "Company"))).toBeNull();
  });

  it("shows the words of the server when another admin changed the target first", () => {
    const stale = "Someone changed this target after you read it. Nothing was saved. Read the targets again, and then make your change.";
    expect(failureWords(new CrmError(stale, 409, "changed_since"), "Could not save the target. Try again.")).toBe(stale);
  });

  it("calls the Undo of the targets, and an Undo that ran already is done", async () => {
    const fetch = vi.fn(async () => new Response(JSON.stringify({ detail: { code: "already_undone", message: "This change is undone already." } }), { status: 409 }));
    vi.stubGlobal("fetch", fetch);
    try {
      await expect(undoTarget("c 1")).resolves.toBeUndefined();
      expect(fetch).toHaveBeenCalledWith("/api/crm/targets/c%201/undo", expect.objectContaining({ method: "POST" }));
      fetch.mockImplementation(async () => new Response(JSON.stringify({ detail: { code: "changed_since", message: "This changed again after this change. Undo the newer change first." } }), { status: 409 }));
      const refused = await undoTarget("c1").catch((e: unknown) => e);
      expect(refused).toBeInstanceOf(CrmError);
      expect((refused as CrmError).message).toBe("This changed again after this change. Undo the newer change first.");
    } finally {
      vi.unstubAllGlobals();
    }
  });
});

describe("the CRM Home", () => {
  const home = (month: TargetLine[], quarter: TargetLine[] = []): HomeTargets => ({
    month_start: "2026-12-01", quarter_start: "2026-10-01", month, quarter,
  });

  it("says nothing without the key, as before the flag", () => {
    expect(homeTargetWords(undefined, money)).toBeNull();
  });

  it("says the company target of this month, and mine when I have one", () => {
    expect(homeTargetWords(home([company, asha]), money)).toBe(
      "62% of target, ₹310000 of ₹500000, this month. Yours: 0% of ₹100000, this month.",
    );
  });

  it("says the wins in other currencies in words, for the company and for me", () => {
    const usd = [{ currency: "USD", amount: 5300, deals: 2 }];
    expect(homeTargetWords(home([{ ...company, apart: usd }, { ...asha, apart: usd }]), money)).toBe(
      "62% of target, ₹310000 of ₹500000, this month. Also won USD 5300, not counted. Yours: 0% of ₹100000, this month. You also won USD 5300, not counted.",
    );
  });

  it("takes the quarter when the month has no target, and says No target, never 0%", () => {
    expect(homeTargetWords(home([], [company]), money)).toBe("62% of target, ₹310000 of ₹500000, this quarter.");
    const empty = homeTargetWords(home([]), money);
    expect(empty).toBe(`${NO_TARGET} this month.`);
    expect(empty).not.toContain("%");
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

  it("says the wins in other currencies under the cell, and the one pipeline of a target", () => {
    const usd = [{ currency: "USD", amount: 5300, deals: 2 }];
    const admin = body([{ ...asha, apart: usd }], true);
    expect(ownerTargetCell(admin, "asha@x.test", "INR", "boss@x.test", money)).toEqual({
      text: "0% of ₹100000", note: "USD 5300 not counted", percent: 0,
    });
    // P2: an owner with only a target of one pipeline is not "No target".
    const sales = { ...asha, pipeline_id: "p1", pipeline_name: "Sales" };
    const only = ownerTargetCell(body([sales], true), "asha@x.test", "INR", "boss@x.test", money);
    expect(only).toEqual({ text: "Only for Sales", title: ONE_PIPELINE_TIP, percent: null });
    const two = body([sales, { ...sales, id: "t3", pipeline_id: "p2", pipeline_name: "Service" }], true);
    expect(ownerTargetCell(two, "asha@x.test", "INR", "boss@x.test", money)?.text).toBe("Only for Sales and Service");
  });

  it("keeps the four columns of before while the flag is off", () => {
    const source = read("./Reports.tsx");
    expect(source).toContain("{targets && <th className={`${TARGET_WIDTH} pb-2 pl-3 text-right font-normal`}>Target</th>}");
    expect(read("../page.tsx")).toContain("targets={targetsFlag ? monthTargets : null}");
  });
});

describe("the Target column while it reads", () => {
  // S2: the column holds its place while the read runs, and a failed read says so.
  const reports = {
    pipeline: { stages: [], count: 0, amount: 0, weighted: 0, currency: "INR", others: [] },
    funnel: { stages: [], deals: 0, transitions: 0, unmatched: [] },
    winLoss: { won: 0, lost: 0, won_amount: 0, lost_amount: 0, win_rate: null, average_cycle_days: null, lost_reasons: [], window_days: 90, since: "2026-10-01T00:00:00Z", undated: 0, others: [] },
    owners: { owners: [{ owner_email: "asha@x.test", open_deals: 2, weighted: 10, won_amount: 5, currency: "INR", others: [] }], omitted: 0, window_days: 90 },
    leadPipelines: null,
  } as unknown as CrmReports;
  const draw = (targets: MonthTargets | null) =>
    renderToStaticMarkup(createElement(Reports, { reports, loading: false, targets, me: "asha@x.test", funnelScreen: createElement("i") }));
  const state = (more: Partial<MonthTargets>): MonthTargets => ({ body: null, loading: false, error: null, retry: none, ...more });

  it("reserves the column with a placeholder while it loads", () => {
    const page = draw(state({ loading: true }));
    expect(page).toContain(">Target</th>");
    expect(page).toContain("animate-pulse");
    expect(page).not.toContain(TARGETS_FAILED);
  });

  it("says in words that the read failed, and offers Try again", () => {
    const page = draw(state({ error: "The connection dropped." }));
    expect(page).toContain(">Target</th>");
    expect(page).toContain(`${TARGETS_FAILED} The connection dropped.`);
    expect(page).toContain("Try again");
  });

  it("gives the Target column one fixed width while it loads, after a failure and when it lands", () => {
    // Should-fix 2: the columns of before never move when the read lands.
    const th = '<th class="w-28 sm:w-36 pb-2 pl-3 text-right font-normal">Target</th>';
    for (const targets of [state({ loading: true }), state({ error: "No." }), state({ body: body([asha], false) })]) {
      const page = draw(targets);
      expect(page).toContain(th);
      expect(page).toContain('<th class="pb-2 pl-2 text-right font-normal">Open</th>');
    }
    expect(draw(state({ body: body([asha], false) }))).toContain('class="inline-block max-w-[6.25rem] sm:max-w-[8.25rem]"');
  });

  it("draws the cell when the read lands, and no column off the flag", () => {
    expect(draw(state({ body: body([asha], false) }))).toMatch(/>0% of ₹1[^<]*</);
    expect(draw(null)).not.toContain(">Target</th>");
    // Off the flag, the number columns keep the classes of before.
    expect(draw(null)).toContain('<th class="pb-2 text-right font-normal">Open</th>');
    expect(draw(null)).toContain('<td class="py-1.5 text-right tabular-nums text-muted-foreground">2</td>');
    expect(draw(state({ body: body([asha], false) }))).toContain('<th class="pb-2 pl-2 text-right font-normal">Open</th>');
    expect(read("./Reports.tsx")).not.toContain(".catch(() => null)");
    expect(read("../lib/useCrmMode.ts")).not.toContain('readTargets("month", null).catch');
  });
});
