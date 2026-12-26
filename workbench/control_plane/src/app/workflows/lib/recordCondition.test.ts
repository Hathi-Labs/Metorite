/**
 * BRAIN-5f-2 fence: which field and which value a record trigger can test, and
 * what the form says at a condition that the gateway refuses.
 *
 * `recordCondition.json` holds the rules and the cases that
 * `tests/unit/test_workflows_node_offer.py` runs over the gateway.
 *
 * Mutations (each was run, and each turned this file red):
 * M1. Drop `f.cause === null` from `conditionFields`: "offers a field exactly when the gateway takes it".
 * M2. Drop the `many` test, or the type test, of `testable`: the same case.
 * M3. Drop the `op` test or the `timer` test of `takesEvent`: "takes a condition exactly when the gateway does".
 * M4. Compare with no `===` in `fitsField`: "takes a value exactly when the gateway does".
 * M5. Let `setCondition` drop another key of the filter: "sets and removes one key only".
 * M6. Let `verbOf` say "becomes" for a new record: "says becomes only for a change".
 * M7. Drop the condition in `setStudioApp`: "never drops the condition with another app or list".
 * M24. Drop `checked.value === value` from `fitsField`: "takes a value exactly when the gateway does".
 * M25. Let `endsWaitingCards` skip the other triggers, or an event that is off: "knows when a waiting card can end".
 */
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { FIELD_TYPE_LIST } from "@/lib/studio/blocks";
import type { FieldSpec } from "@/lib/studio/fieldCheck";
import type { PackageDetail } from "@/lib/studio/realDoor";

import { cleanTriggers, setEventType, setFilterKey, setStudioApp } from "./eventTriggers";
import {
  LIST_CLOSED,
  NEEDS_EVENT,
  NEEDS_LIST,
  NO_READ,
  NO_READ_FORM,
  conditionFields,
  conditionOf,
  conditionProblem,
  conditionText,
  endsWaitingCards,
  fitsField,
  hasCondition,
  meaningNote,
  setCondition,
  shapeProblem,
} from "./recordCondition";
import { sourceView } from "./recordValues";
import type { RecordWrite, TriggerSpec } from "./types";

const read = (name: string) => JSON.parse(readFileSync(new URL(name, import.meta.url), "utf8"));
const FILE = read("./recordCondition.json");
const A = "11111111-1111-4111-8111-111111111111";
const rules = FILE.rules;
const rw: RecordWrite = {
  open_cards_max: 5, blocked: null, values: read("./recordValues.json").values, secret_names: read("./hiddenFields.json").names, condition: rules,
};
const row = (f: object) => ({ label: null, required: false, many: false, options: null, to: null, hot: false, ...f });
const app = (fields: object[], ruleRows: object[] = [], more: object = {}): PackageDetail => ({
  id: A, name: "Expenses", access: "owner", views: [], pages: [], nav: [], actions: [],
  objects: [{ id: "o1", name: "claim", label: "Claim", fields: fields.map(row), rules: ruleRows }], ...more,
}) as unknown as PackageDetail;
const viewOf = (detail: PackageDetail | null) => sourceView({ package_id: A, object: "claim" }, detail, rw);
const FIELDS = [
  { key: "status", type: "select", label: "Status", options: ["Pending", "Approved"] },
  { key: "note", type: "text", label: "Note" }, { key: "paid", type: "checkbox", label: "Paid" },
  { key: "due", type: "date", label: "Due" }, { key: "cost", type: "money", label: "Cost" },
  { key: "iban_secret", type: "text", label: "Bank code" }, { key: "health", type: "text", label: "Health", sensitivity: "personal" },
  { key: "total", type: "number", label: "Total" },
];
const view = viewOf(app(FIELDS, [{ kind: "formula", target: "total" }]));
const trig = (when?: unknown, type = "studio.record.updated", filter: object = {}): TriggerSpec => ({
  kind: "event", enabled: true,
  config: { source: "studio", event_type: type, filter: { package_id: A, object: "claim", ...filter, ...(when === undefined ? {} : { when }) } },
});
const problem = (t: TriggerSpec, v = view) => conditionProblem(t, v, rules)?.text ?? null;
const APPROVED = { field: "status", value: "Approved" };

describe("the offer over the cases of the gateway", () => {
  it("offers a field exactly when the gateway takes it", () => {
    let taken = 0;
    for (const type of FIELD_TYPE_LIST) {
      for (const mark of FILE.marks) {
        if (mark.not?.includes(type)) continue;
        const key = mark.key ?? "into";
        const options = ["select", "multiSelect"].includes(type) ? { options: ["a", "b"] } : {};
        const can = mark.unread ? { can: { claim: { verbs: [], closed: [], unread: [key], noNew: [] } } } : {};
        const v = viewOf(app([{ key, type, ...options, ...mark.field }], mark.rule ? [{ kind: mark.rule, target: key }] : [], can));
        const wants = mark.takes && rules.types.includes(type);
        expect(conditionFields(v, rules).length === 1, `${type}: ${mark.why}`).toBe(wants);
        // The list and the reason at a stored condition agree.
        if (type in FILE.samples) expect(problem(trig({ field: key, value: FILE.samples[type] }), v) === null, `${type}: ${mark.why}`).toBe(wants);
        taken += wants ? 1 : 0;
      }
    }
    expect(taken).toBe(10);
  });

  it("takes a value exactly when the gateway does", () => {
    for (const c of FILE.values) {
      const spec = { key: "k", type: c.type, options: ["a", "b"] } as FieldSpec;
      expect(fitsField(spec, c.value), JSON.stringify(c)).toBe(c.fits);
    }
    // The gateway compares letter for letter. So a value that the check rewrites is not the value of the store.
    expect(fitsField({ key: "k", type: "datetime" } as FieldSpec, "2026-01-02T03:04:05Z")).toBe(true);
    expect(fitsField({ key: "k", type: "datetime" } as FieldSpec, "2026-01-02T05:04:05+02:00")).toBe(false);
  });

  it("takes a condition exactly when the gateway does", () => {
    for (const c of FILE.triggers) {
      const t: TriggerSpec = { kind: "event", enabled: true, config: { source: "studio", event_type: c.type, filter: c.filter } };
      expect(shapeProblem(t, rules) === null, c.why).toBe(c.takes);
    }
    for (const c of FILE.shapes) {
      expect(conditionOf(trig(c.when)) !== null, JSON.stringify(c.when)).toBe(c.ok);
      expect(hasCondition(trig(c.when))).toBe(true);
    }
  });

  it("knows when a waiting card can end", () => {
    const own: TriggerSpec = { ...trig(FILE.shapes[0].when), config: { source: "studio", event_type: "studio.record.updated", filter: { package_id: "p", object: "claim", when: FILE.shapes[0].when } } };
    expect(endsWaitingCards([own], 0)).toBe(true);
    for (const c of FILE.others) {
      const other: TriggerSpec = { kind: "event", enabled: true, config: c.config };
      expect(endsWaitingCards([other, own], 1), c.why).toBe(!c.hears);
      expect(endsWaitingCards([{ ...other, enabled: false }, own], 1), c.why).toBe(true);
    }
    expect(endsWaitingCards([{ kind: "webhook", enabled: true, config: { source: "studio" } }, own], 1)).toBe(true);
    expect(endsWaitingCards([{ ...own, enabled: false }], 0)).toBe(false);
    expect(endsWaitingCards([own], 4)).toBe(false);
  });

  it("offers nothing of a list that the owner cannot read", () => {
    for (const detail of [null, app(FIELDS, [], { access: "viewer" }), app(FIELDS, [], { objects: [] })]) {
      expect(conditionFields(viewOf(detail), rules)).toEqual([]);
      expect(problem(trig(APPROVED), viewOf(detail))).toBe(LIST_CLOSED);
    }
  });
});

describe("a stored condition", () => {
  it("says in plain words why it no longer fits", () => {
    expect(problem(trig(APPROVED))).toBeNull();
    expect(problem(trig())).toBeNull();
    // No value yet, and an app that is not read, are no misfit.
    expect(problem(trig({ field: "status", value: "" }))).toBeNull();
    expect(conditionProblem(trig({ field: "gone", value: "x" }), undefined, rules)).toBeNull();
    expect(problem(trig({ field: "stage", value: "x" }))).toContain("The Claim has no field “stage” now.");
    expect(problem(trig({ field: "status", value: "Signed off" }))).toContain("“Signed off” is not a value of Status now.");
    expect(problem(trig({ field: "cost", value: "5" }))).toContain("cannot test Cost, because of the kind of value");
    expect(problem(trig({ field: "health", value: "x" }))).toContain("Health is a sensitive field");
    expect(problem(trig({ field: "iban_secret", value: "x" }))).toContain("Bank code says that it holds a secret");
    expect(problem(trig({ field: "total", value: 5 }))).toContain("The app computes Total");
    expect(problem(trig("Approved"))).toBe(NO_READ_FORM);
    expect(problem(trig(APPROVED, "studio.record.deleted"))).toBe(NEEDS_EVENT);
    expect(problem(trig(APPROVED, "studio.record.updated", { object: "" }))).toBe(NEEDS_LIST);
    // Only a value misfit keeps the field, so the owner picks another value there.
    expect(conditionProblem(trig({ field: "status", value: "x" }), view, rules)?.value).toBe(true);
    expect(conditionProblem(trig({ field: "stage", value: "x" }), view, rules)?.value).toBe(false);
  });

  it("sets and removes one key only", () => {
    const other: TriggerSpec = { kind: "schedule", enabled: true, config: { cron: "0 9 * * *" } };
    const start = [other, trig(undefined, "studio.record.updated", { op: "update" })];
    const set = setCondition(start, 1, APPROVED);
    expect(set[0]).toBe(other);
    expect(set[1].config.filter).toEqual({ package_id: A, object: "claim", op: "update", when: APPROVED });
    expect(setCondition(set, 1, null)).toEqual(start);
    expect("filter" in setCondition([{ ...start[1], config: { source: "studio", filter: { when: APPROVED } } }], 0, null)[0].config).toBe(false);
    expect(setCondition(start, 7, APPROVED)).toBe(start);
  });

  it("never drops the condition with another app or list, and an untouched one saves as it is", () => {
    const t = [trig(APPROVED)];
    const when = (list: TriggerSpec[]) => (list[0].config.filter as Record<string, unknown>).when;
    expect(when(setStudioApp(t, 0, "other"))).toEqual(APPROVED);
    expect(when(setFilterKey(t, 0, "object", "job"))).toEqual(APPROVED);
    expect(when(setFilterKey(t, 0, "object", ""))).toEqual(APPROVED);
    expect(when(setEventType(t, 0, "studio.record.deleted"))).toEqual(APPROVED);
    expect(cleanTriggers(t)).toEqual(t);
    const odd = [trig({ field: "status", value: " Approved " })];
    expect(cleanTriggers(odd)).toEqual(odd);
    // An unset value goes to the gateway, which refuses it. It never leaves in silence.
    expect(when(cleanTriggers([trig({ field: "status", value: "" })]))).toEqual({ field: "status", value: "" });
  });
});

describe("the words", () => {
  it("says becomes only for a change", () => {
    const status = view.fields[0];
    expect(conditionText(trig(APPROVED), status)).toBe("Only when Status becomes “Approved”.");
    expect(conditionText(trig(APPROVED, "studio.record.created"), status)).toBe("Only when Status is “Approved”.");
    expect(meaningNote(trig(APPROVED))).toContain("already has it starts nothing");
    expect(meaningNote(trig(APPROVED, "studio.record.created"))).toContain("does not hear a later change");
  });

  it("reads with no app, and says a tick and a date as the app does", () => {
    expect(conditionText(trig(APPROVED))).toBe("Only when the field “status” becomes “Approved”.");
    expect(conditionText(trig({ field: "paid", value: false }))).toBe("Only when the field “paid” becomes “No”.");
    expect(conditionText(trig({ field: "paid", value: true }), view.fields[2])).toBe("Only when Paid becomes “Yes”.");
    expect(conditionText(trig({ field: "due", value: "2026-12-25" }), view.fields[3])).toMatch(/Dec/);
    expect(conditionText(trig([1]))).toBe(NO_READ);
  });
});
