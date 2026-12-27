/**
 * The tests of the rules of a visit (`../visiting.ts`): the days and the weeks of the member, late, two visits at one time,
 * the lists of each page, and the report for the customer. They import no test library: vitest's `it` and `expect` fit.
 *
 * Each time is made in local time, so the cases hold in each time zone.
 */
import {
  addDays, boxTime, clashes, codeOf, customerReport, dayOf, hoursText, isDay, isLate, isoDay, isoTime, lateText, lengthText, mondayOf, myDay, nearDay, newCode, nextStep, slotText,
  startOfDay, toPlan, typedTime, weekOf, type Standing, type Status,
} from "../visiting";
import type { TestKit } from "./data.test";

const at = (day: string, clock: string): string => isoTime(typedTime(`${day}T${clock}`)!);
const ms = (day: string, clock: string): number => typedTime(`${day}T${clock}`)!;
const TODAY = "2026-12-23"; // A Wednesday.
const visit = (id: string, startsAt: string, more: Partial<Standing> & { engineerName?: string } = {}) =>
  ({ id, startsAt, minutes: 60, status: "planned" as Status, engineer: "asha@example.in", engineerName: "Asha", ...more });
const ids = (rows: readonly { id: string }[]) => rows.map((r) => r.id).join(",");

export default function tests({ test, expect }: TestKit): void {
  test("a day, a week and a time read as the member sees them", () => {
    expect([mondayOf(TODAY), mondayOf("2026-12-21"), mondayOf("2026-12-27"), mondayOf("2027-01-01")]).toEqual(["2026-12-21", "2026-12-21", "2026-12-21", "2026-12-28"]);
    expect([addDays("2026-12-31", 1), addDays("2024-02-28", 1), addDays("2026-03-01", -1)]).toEqual(["2027-01-01", "2024-02-29", "2026-02-28"]);
    expect([nearDay(TODAY, TODAY), nearDay("2026-12-24", TODAY), nearDay("2026-12-22", TODAY), nearDay("2026-12-26", TODAY)]).toEqual(["Today", "Tomorrow", "Yesterday", "Sat 26 Dec 2026"]);
    expect([isDay("2026-02-30"), typedTime("2026-02-30T10:00"), typedTime("2026-02-28T24:00"), typedTime("")]).toEqual([false, null, null, null]);
    expect(boxTime(ms(TODAY, "09:05"))).toBe("2026-12-23T09:05");
    expect([isoDay(startOfDay(TODAY)), isoDay(startOfDay(TODAY) - 1)]).toEqual([TODAY, "2026-12-22"]);
    expect([lengthText(45), lengthText(60), lengthText(90), lengthText(480)]).toEqual(["45 min", "1 h", "1 h 30 min", "8 h"]);
    expect([hoursText({ startsAt: at(TODAY, "14:30"), minutes: 90 }), hoursText({ startsAt: at(TODAY, "23:30"), minutes: 60 })]).toEqual(["14:30 to 16:00", "23:30 to 00:30 the next day"]);
    expect(slotText({ startsAt: at("2026-12-24", "09:00"), minutes: 30 }, TODAY)).toBe("Tomorrow, 09:00 to 09:30");
  });

  // Mutations: compare days in UTC in `isoDay`; drop `LATE_AFTER`; make a visit on site late by its hour.
  test("late starts 15 minutes after the start, and a visit on site is late on a later day, after its end", () => {
    const v = visit("a", at(TODAY, "10:00"));
    expect([isLate(v, ms(TODAY, "10:15")), isLate(v, ms(TODAY, "10:16")), isLate({ ...v, status: "on the way" }, ms(TODAY, "10:16"))]).toEqual([false, true, true]);
    const night = visit("b", at(TODAY, "23:30"), { status: "on site" });
    expect([isLate(night, ms(TODAY, "23:59")), isLate(night, ms("2026-12-24", "00:30")), isLate(night, ms("2026-12-24", "00:31"))]).toEqual([false, false, true]);
    // Mutation: drop the length. A night visit of 8 hours then reads as late after 30 minutes of its second day.
    const shift = visit("c", at(TODAY, "22:00"), { status: "on site", minutes: 480 });
    expect([isLate(shift, ms("2026-12-24", "00:30")), isLate(shift, ms("2026-12-24", "06:00")), isLate(shift, ms("2026-12-24", "06:01")), lateText(shift, ms("2026-12-24", "00:30"))]).toEqual([false, false, true, ""]);
    // An engineer who works longer than the plan, on the same day, is not late.
    expect(isLate({ ...v, status: "on site" }, ms(TODAY, "18:00"))).toBe(false);
    // Mutation: use the planned start of a visit on site. A visit of yesterday's plan is then late 5 minutes after the arrival.
    const moved = { ...visit("m", at("2026-12-22", "15:00"), { status: "on site" }), arrivedAt: at(TODAY, "10:00") };
    expect([isLate(moved, ms(TODAY, "10:05")), lateText(moved, ms(TODAY, "10:05")), isLate(moved, ms(TODAY, "18:00")), isLate(moved, ms("2026-12-24", "00:01"))]).toEqual([false, "", false, true]);
    expect(isLate({ ...moved, status: "planned" }, ms(TODAY, "10:05"))).toBe(true);
    for (const status of ["done", "missed", "cancelled"] as const) expect(isLate({ ...v, status }, ms("2026-12-30", "10:00"))).toBe(false);
    expect([lateText(v, ms(TODAY, "10:40")), lateText(v, ms(TODAY, "13:10")), lateText(v, ms("2026-12-26", "10:00")), lateText(night, ms("2026-12-24", "08:00")), lateText(v, ms(TODAY, "09:00"))])
      .toEqual(["40 min late", "3 h late", "3 days late", "Not finished", ""]);
  });

  test("two visits clash when their times cross, and not when one starts at the end of the other", () => {
    const rows = [visit("a", at(TODAY, "10:00")), visit("b", at(TODAY, "11:00")), visit("c", at(TODAY, "10:30"), { engineer: "ben@example.in" }), visit("d", at(TODAY, "10:30"), { status: "missed" })];
    const plan = { engineer: "Asha@Example.in", startsAt: at(TODAY, "10:30"), minutes: 30 };
    expect(ids(clashes(rows, plan))).toBe("a");
    expect(ids(clashes(rows, { ...plan, minutes: 31 }))).toBe("a,b");
    expect(ids(clashes(rows, { ...plan, id: "a" }))).toBe("");
    expect(ids(clashes(rows, { ...plan, engineer: "" }))).toBe("");
  });

  test("My day holds the open visits up to today, the next one first, and no visit of another engineer", () => {
    const rows = [
      visit("later", at(TODAY, "15:00")), visit("soon", at(TODAY, "11:00")), visit("way", at(TODAY, "12:00"), { status: "on the way" }), visit("old", at("2026-12-21", "10:00")),
      visit("done", at(TODAY, "08:00"), { status: "done" }), visit("off", at(TODAY, "08:00"), { status: "cancelled" }), visit("next", at("2026-12-24", "09:00")),
      visit("last", at("2026-12-22", "09:00"), { status: "done" }), visit("ben", at(TODAY, "09:00"), { engineer: "ben@example.in" }), visit("free", at(TODAY, "09:00"), { engineer: "" }),
    ];
    const day = myDay(rows, "ASHA@example.in", TODAY);
    expect([ids(day.todo), ids(day.over), ids(day.tomorrow)]).toEqual(["way,old,soon,later", "done", "next"]);
    // Mutation: use the planned day of a visit that is done. The work of today is then in no list.
    const early = { ...visit("early", at("2026-12-24", "09:00"), { status: "done" }), closedAt: at(TODAY, "16:00") };
    const before = { ...visit("before", at(TODAY, "09:00"), { status: "done" }), closedAt: at("2026-12-22", "16:00") };
    const closed = myDay([early, before], "asha@example.in", TODAY);
    expect([ids(closed.over), ids(closed.tomorrow), ids(myDay([early, before], "asha@example.in", "2026-12-22").over)]).toEqual(["early", "", "before"]);
    // Mutation: use the planned day of a visit that has started. An engineer who goes a day early then has nothing to do today.
    const ahead = myDay([visit("site", at("2026-12-24", "09:00"), { status: "on site" }), visit("road", at("2026-12-25", "09:00"), { status: "on the way" }), visit("next", at("2026-12-24", "11:00"))], "asha@example.in", TODAY);
    expect([ids(ahead.todo), ids(ahead.tomorrow)]).toEqual(["site,road", "next"]);
    // A viewer with no email never gets the visits with no engineer.
    expect(ids(myDay(rows, "", TODAY).todo)).toBe("");
  });

  test("the edge of a day and of a week stays in the day of the member", () => {
    const rows = [visit("sun", at("2026-12-20", "23:59")), visit("mon", at("2026-12-21", "00:00")), visit("end", at("2026-12-27", "23:59"), { engineer: "", engineerName: "" }), visit("after", at("2026-12-28", "00:00"))];
    const week = weekOf(rows, "2026-12-21");
    expect(week.map((w) => [w.name, w.days.map((d) => ids(d)).join("|")])).toEqual([["No engineer", "||||||end"], ["Asha", "mon||||||"]]);
    expect(rows.map((r) => dayOf(r))).toEqual(["2026-12-20", "2026-12-21", "2026-12-27", "2026-12-28"]);
    expect(weekOf([visit("x", at(TODAY, "10:00"), { status: "cancelled" })], "2026-12-21")).toEqual([]);
  });

  test("To plan holds each visit once: late, missed, no engineer, then the follow-ups", () => {
    const rows = [
      visit("late", at(TODAY, "08:00"), { engineer: "" }), visit("missed", at("2026-12-22", "08:00"), { status: "missed" }), visit("free", at("2026-12-24", "08:00"), { engineer: "" }),
      visit("ask", at("2026-12-22", "08:00"), { status: "done" }), visit("ok", at("2026-12-22", "08:00"), { status: "done" }), visit("fine", at("2026-12-24", "08:00")),
    ];
    const p = toPlan(rows, ms(TODAY, "10:00"), (r) => r.id === "ask");
    expect([ids(p.late), ids(p.missed), ids(p.free), ids(p.follow)]).toEqual(["late", "missed", "free", "ask"]);
    expect([nextStep(rows[2]).includes("engineer"), nextStep({ ...rows[3] }, true), nextStep(rows[3])]).toEqual([true, "Plan the follow-up.", ""]);
  });

  test("a visit number is easy to say, and a member can leave out its first letter", () => {
    let i = 0;
    expect(newCode(() => [0, 0.5, 0.99, 0.1, 0.3][i++])).toBe("V-2HZ5B");
    for (let k = 0; k < 200; k += 1) expect(/^V-[2-9A-HJKMNP-TV-Z]{5}$/.test(newCode())).toBe(true);
    expect([codeOf(" v-7k3qd "), codeOf("7k3qd"), codeOf("Lotus Packaging")]).toEqual(["V-7K3QD", "V-7K3QD", "LOTUSPACKAGING"]);
  });

  test("the report for the customer leaves out each empty part and an email", () => {
    const v = { arrivedAt: "", code: "V-7K3QD", customer: "Lotus Packaging", startsAt: at(TODAY, "10:00"), address: "Plot 14\nPune", engineerName: "Rohan Mehta", workDone: "Changed the heater.", partsUsed: "", followUp: "Replace the rail.", acceptedBy: "Farah Shaikh" };
    expect(customerReport(v)).toBe("Report of our visit to Lotus Packaging on 23 Dec 2026\nSite: Plot 14, Pune\nEngineer: Rohan Mehta\nVisit number: V-7K3QD\n\nWhat was done:\nChanged the heater.\n\nStill to do:\nReplace the rail.\n\nAccepted by: Farah Shaikh");
    // The day is the day of arrival, also when the plan or the end is on another day.
    expect([customerReport({ ...v, arrivedAt: at("2026-12-24", "23:40") }).split("\n")[0], customerReport({ ...v, arrivedAt: "" }).split("\n")[0]]).toEqual(["Report of our visit to Lotus Packaging on 24 Dec 2026", "Report of our visit to Lotus Packaging on 23 Dec 2026"]);
    expect(customerReport({ ...v, engineerName: "rohan@example.in", followUp: "", acceptedBy: "", address: "" })).toBe("Report of our visit to Lotus Packaging on 23 Dec 2026\nVisit number: V-7K3QD\n\nWhat was done:\nChanged the heater.");
  });
}
