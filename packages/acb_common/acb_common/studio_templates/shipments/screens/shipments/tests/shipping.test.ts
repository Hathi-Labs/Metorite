/**
 * The tests of the rules of a shipment (`../shipping.ts`): the stages, what is late, the Today page, the times and the
 * text for the customer. They import no test library: vitest's `it` and `expect` fit the `TestKit`.
 */
import {
  boxTime, codeOf, customerText, dueText, isDay, isDueToday, isLate, isoTime, kindOf, nextStage, nextStep, numberText, readPackages, readWeight, stageOf, STAGES,
  summaryOf, todayLists, trackOf, typedTime, whenText, type ForCustomer, type Stage, type Standing,
} from "../shipping";
import type { TestKit } from "./data.test";

const TODAY = "2026-12-23";
const ship = (extra: Partial<Standing & { reference: string; carrier: string }> = {}) => ({
  reference: "SO-1", carrier: "Bluewing Cargo", stage: "in transit" as Stage, due: "2026-12-25", problem: "", ...extra,
});
const told = (extra: Partial<ForCustomer> = {}): ForCustomer => ({
  reference: "SO-1", stage: "in transit", due: "2026-12-25", origin: "Pune", destination: "Nagpur", carrier: "Bluewing Cargo", tracking: "BWC1", lastPlace: "Aurangabad hub",
  receiver: "", deliveredAt: "", ...extra,
});

export default function tests({ test, expect }: TestKit): void {
  test("the next stage skips customs, and out for delivery leads to the delivery form", () => {
    expect(STAGES.map((s) => nextStage(s.id))).toEqual(["picked up", "in transit", "out for delivery", "out for delivery", null, null]);
    expect([stageOf("nonsense").id, kindOf("toString"), kindOf("solved")]).toEqual(["booked", "moved", "solved"]);
  });

  test("late starts the day after the due day, and a delivered shipment is never late", () => {
    expect(["2026-12-22", "2026-12-23", "2026-12-24", ""].map((due) => isLate(ship({ due }), TODAY))).toEqual([true, false, false, false]);
    expect(["2026-12-22", "2026-12-23"].map((due) => isDueToday(ship({ due }), TODAY))).toEqual([false, true]);
    expect([isLate(ship({ due: "2026-12-01", stage: "delivered" }), TODAY), isDueToday(ship({ due: TODAY, stage: "delivered" }), TODAY)]).toEqual([false, false]);
    expect(["2026-12-20", "2026-12-22", TODAY, "2026-12-24", "2027-01-03", ""].map((due) => dueText(ship({ due }), TODAY)))
      .toEqual(["3 days late", "1 day late", "Due today", "Due tomorrow", "Due 3 Jan 2027", "No due date"]);
  });

  test("the Today page holds each shipment once: late, then problems, then due today", () => {
    const rows = [
      ship({ reference: "D", due: TODAY }), ship({ reference: "P", problem: "Broken" }), ship({ reference: "L2", due: "2026-12-21", problem: "Lost" }),
      ship({ reference: "L1", due: "2026-12-20" }), ship({ reference: "M" }), ship({ reference: "X", stage: "delivered", due: "2026-12-01" }),
      ship({ reference: "XP", stage: "delivered", problem: "One box is wet" }), ship({ reference: "PT", due: TODAY, problem: "Wrong gate" }),
    ];
    const lists = todayLists(rows, TODAY);
    expect([lists.late, lists.problem, lists.due].map((l) => l.map((r) => r.reference))).toEqual([["L1", "L2"], ["PT", "P", "XP"], ["D"]]);
    expect(summaryOf(rows, TODAY)).toEqual({ moving: 6, late: 2, problem: 4, today: 2, delivered: 2, act: 6 });
  });

  test("the next step names the problem first, then a call for a late one, then the work of the stage", () => {
    expect(nextStep(ship({ due: "2026-12-20", problem: "The truck broke down" }), TODAY)).toBe("Solve the problem: The truck broke down.");
    expect(nextStep(ship({ due: "2026-12-20" }), TODAY)).toBe("Call Bluewing Cargo, then enter the new delivery day under Update.");
    expect(nextStep(ship({ due: "2026-12-20", stage: "booked", carrier: "" }), TODAY)).toBe("Call the carrier, because nobody picked it up yet. Then enter the new delivery day under Update.");
    expect(nextStep(ship({ due: "2026-12-20", stage: "customs" }), TODAY)).toBe("Check the customs papers, then enter the new delivery day under Update.");
    expect(nextStep(ship({ due: "2026-12-20", stage: "out for delivery" }), TODAY)).toBe("Ask Bluewing Cargo if it arrived. If not, enter the new delivery day under Update.");
    expect(nextStep(ship({ stage: "customs" }), TODAY)).toBe("Check the customs papers.");
    expect(nextStep(ship({ stage: "booked" }), TODAY)).toBe("Get it picked up.");
    expect([nextStep(ship({ stage: "delivered" }), TODAY), nextStep(ship({ stage: "delivered", problem: "One box is wet." }), TODAY)]).toEqual(["", "Solve the problem: One box is wet."]);
  });

  test("the track shows customs only when the shipment is or was there, and no day after the present stage", () => {
    const line = (stage: Stage, day: string, kind: "moved" | "problem" | "booked" | "updated" = "moved") => ({ kind, stage, happenedAt: [day, "T06:00:00Z"].join("") });
    const plain = trackOf("in transit", [line("in transit", "2026-12-23", "updated"), line("in transit", "2026-12-22", "problem"), line("in transit", "2026-12-21"), line("booked", "2026-12-20", "booked")]);
    expect([plain.steps.map((s) => s.id), plain.at]).toEqual([["booked", "picked up", "in transit", "out for delivery", "delivered"], 2]);
    expect(plain.steps.map((s) => s.day)).toEqual(["20 Dec 2026", "", "21 Dec 2026", "", ""]);
    const past = trackOf("out for delivery", [line("out for delivery", "2026-12-23"), line("customs", "2026-12-22")]);
    expect([past.steps.length, past.at, past.steps[3].id]).toEqual([6, 4, "customs"]);
    // The shipment went back from customs, so the track shows neither customs nor a day of a later stage.
    const back = trackOf("picked up", [line("picked up", "2026-12-23"), line("customs", "2026-12-22"), line("in transit", "2026-12-21"), line("picked up", "2026-12-19")]);
    expect([back.steps.length, back.at, back.steps.map((s) => s.day)]).toEqual([5, 1, ["", "23 Dec 2026", "", "", ""]]);
  });

  test("a typed time is a real local time, and it keeps the minute", () => {
    const t = new Date(2026, 11, 23, 14, 30).getTime();
    expect([boxTime(t), typedTime("2026-12-23T14:30") === t, typedTime(boxTime(t)) === t]).toEqual(["2026-12-23T14:30", true, true]);
    expect(["", "2026-02-30T10:00", "2026-12-23T24:00", "23/12/2026"].map(typedTime)).toEqual([null, null, null, null]);
    expect([whenText(isoTime(t)), whenText("nonsense"), isDay("2026-02-29"), isDay("2028-02-29")]).toEqual(["23 Dec 2026, 14:30", "", false, true]);
  });

  test("packages are whole and 1 or more, and a weight takes 3 decimals", () => {
    expect(["1", "1,250", "12.0"].map((t) => readPackages(t).value)).toEqual([1, 1250, 12]);
    expect(["0", "1.5", "-2", "three", "1,5", "100000"].map((t) => readPackages(t).problem)).toEqual([
      "A shipment holds 1 package or more.", "Enter a whole number, such as 3.", "Enter a whole number, such as 3.", "Enter a whole number, such as 3.",
      "Enter a whole number, such as 3.", "Enter 99,999 or less.",
    ]);
    expect([readWeight("42.505").value, readWeight("0,500").problem, readWeight("1.2345").problem, readWeight("0").problem])
      .toEqual([42.505, "Enter a number, such as 12 or 12.5.", "Use at most 3 decimals.", "Enter a weight above 0, or leave it empty."]);
    expect([numberText(0.1 + 0.2), codeOf("  so  2041 ")]).toEqual(["0.3", "SO 2041"]);
  });

  test("the text for the customer says where the shipment is and when it is due", () => {
    expect(customerText(told(), TODAY)).toBe("Your shipment SO-1 to Nagpur (Bluewing Cargo tracking number BWC1) is on its way, and its last known place is Aurangabad hub. It is due on 25 Dec 2026.");
    expect(customerText(told({ stage: "booked", lastPlace: "" }), TODAY)).toBe("Your shipment SO-1 to Nagpur is booked, and it waits for its pickup from Pune. It is due on 25 Dec 2026.");
    expect(customerText(told({ stage: "booked", lastPlace: "Pune depot" }), TODAY)).toBe("Your shipment SO-1 to Nagpur is booked, and it waits for its pickup from Pune. Its last known place is Pune depot. It is due on 25 Dec 2026.");
    expect(customerText(told({ due: "2026-12-20", tracking: "", lastPlace: "" }), TODAY)).toBe("Your shipment SO-1 to Nagpur is on its way. It was due on 20 Dec 2026, so it is late.");
    expect(customerText(told({ stage: "out for delivery", due: TODAY, tracking: "", lastPlace: "" }), TODAY)).toBe("Your shipment SO-1 to Nagpur is out for delivery. It is due today.");
    expect(customerText(told({ stage: "delivered", receiver: "Farah Shaikh", deliveredAt: isoTime(new Date(2026, 11, 22, 9).getTime()) }), TODAY))
      .toBe("Your shipment SO-1 to Nagpur was delivered on 22 Dec 2026. Farah Shaikh received it.");
  });
}
