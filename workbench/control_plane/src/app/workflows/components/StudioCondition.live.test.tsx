/**
 * BRAIN-5f-2 fence, the controls at work: the value that the form shows is the
 * value that a save sends, in its own type, and the focus never leaves for the page.
 * Mutations (each was run, and each turned this file red):
 * M20. Key a new row by its place in `rowKey`: the two cases of two new events.
 * M21. Save a tick, or a number, as text in `StudioCondition.tsx`: "saves each value in the type of its field".
 * M22. Drop the focus after "Remove the condition", or `containFocus` and the focus of `pick`: the two focus cases.
 * M23. Drop the same-field guard: "keeps the value at a pick of the same field".
 * M26. Count no press of "Remove the condition": "gives the focus back each time".
 */
import { MiniEvent, miniDocument, type MiniElement } from "@/lib/testing/miniDom";

import { readFileSync } from "node:fs";
import { act, createElement, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { clearAll, put } from "@/lib/dataCache";

import { addEvent, cleanTriggers, patchAt } from "../lib/eventTriggers";
import type { RecordWrite, TriggerSpec } from "../lib/types";
import TriggerPanel from "./TriggerPanel";

const read = (name: string) => JSON.parse(readFileSync(new URL(`../lib/${name}`, import.meta.url), "utf8"));
const A = "11111111-1111-4111-8111-111111111111";
const recordWrite: RecordWrite = {
  open_cards_max: 5, blocked: null, values: read("recordValues.json").values, secret_names: read("hiddenFields.json").names,
  condition: read("recordCondition.json").rules,
};
const f = (key: string, type: string, label: string, more: object = {}) => ({ key, type, label, required: false, many: false, options: null, to: null, hot: false, ...more });
const APP = {
  id: A, name: "Expenses", access: "owner", actions: [], views: [], pages: [], nav: [],
  objects: [{ id: "o", name: "claim", label: "Claim", rules: [], fields: [
    f("status", "select", "Status", { options: ["Pending", "Approved"] }), f("size", "select", "Size", { options: ["5", "10"] }),
    f("total", "number", "Total"), f("paid", "checkbox", "Paid"), f("due", "date", "Due"), f("note", "text", "Note")] }],
};
const config = (when?: object, type = "studio.record.updated") =>
  ({ source: "studio", event_type: type, filter: { package_id: A, object: "claim", ...(when ? { when } : {}) } });
const stored = (when?: object, type?: string): TriggerSpec => ({ id: "t1", kind: "event", enabled: true, config: config(when, type) });
/** A new event of the owner, as "Add event" makes it, with the condition set after it. */
const added = (list: TriggerSpec[], when: object) => patchAt(addEvent(list), list.length, { config: config(when) });

let root: Root;
let now: TriggerSpec[];
async function open(start: TriggerSpec[]) {
  now = start;
  function Host() {
    const [triggers, set] = useState(start);
    return createElement(TriggerPanel, {
      triggers, published: true, onClose: () => {}, studioPicker: true, recordWrite, crmForms: false,
      onChange: (next: TriggerSpec[]) => { now = next; set(next); },
    });
  }
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
  // The panel reads its two lists again behind the cache, so the first draw ends a moment later.
  await act(async () => root.render(createElement(Host)));
}
/** What the gateway gets, from the text of the request. */
const sent = () => JSON.parse(JSON.stringify(cleanTriggers(now)));
const when = (i = 0) => sent().filter((t: TriggerSpec) => t.kind === "event")[i].config.filter.when;
const all = (label: string) => miniDocument.querySelectorAll(`[aria-label="${label}"]`);
const button = (words: string) => miniDocument.querySelectorAll("button").find((b) => b.textContent === words)!;
const active = () => miniDocument.activeElement;
const press = (el: MiniElement) => act(() => el.press());
const key = (name: string) => act(() => { active().dispatchEvent(new MiniEvent("keydown", { key: name })); });
const choose = (list: string, option: string) => {
  press(all(list)[0]);
  press(miniDocument.querySelectorAll('[role="option"]').find((o) => o.textContent === option)!);
};
const typeIn = (label: string, text: string) => act(() => all(label)[0].enter(text));

const FIELDS = "Field that the condition tests";
beforeEach(() => {
  clearAll();
  vi.stubGlobal("fetch", () => new Promise(() => {}));
  put("/api/studio/packages?scope=seen", [{ id: A, name: "Expenses", mine: true }]);
  put(`/api/studio/packages/${A}`, APP);
});
afterEach(() => {
  act(() => root.unmount());
  vi.unstubAllGlobals();
  clearAll();
});

describe("the row of an event keeps its own controls", () => {
  const TWO = { a: { field: "total", value: 100 }, b: { field: "total", value: 200 } };
  const shown = () => all("Value of Total").map((e) => e.value);

  it("shows what it saves after the first of two new events leaves", async () => {
    await open(added(added([], TWO.a), TWO.b));
    expect(shown()).toEqual(["100", "200"]);
    press(all("Remove event 1")[0]);
    expect([shown(), when()]).toEqual([["200"], TWO.b]);
    expect(Object.keys(sent()[0]).sort()).toEqual(["config", "enabled", "kind"]);
  });

  it("shows what it saves after the schedule goes off or on", async () => {
    const schedule: TriggerSpec = { kind: "schedule", enabled: true, config: { cron: "0 9 * * *" } };
    await open(added(added([schedule], TWO.a), TWO.b));
    const boxes = miniDocument.querySelectorAll('input[type="checkbox"]');
    const [first] = all("Value of Total");
    for (const kinds of [["event", "event"], ["event", "event", "schedule"]]) {
      press(boxes[1]);
      expect(sent().map((t: TriggerSpec) => t.kind)).toEqual(kinds);
      expect([shown(), when(0), when(1)]).toEqual([["100", "200"], TWO.a, TWO.b]);
      // The same control, so what a person types there stays too.
      expect(all("Value of Total")[0]).toBe(first);
    }
  });
});

describe("the condition through its controls", () => {
  it("saves each value in the type of its field", async () => {
    await open([stored()]);
    choose(FIELDS, "Status");
    expect(when()).toEqual({ field: "status", value: "" });
    choose("Value of Status", "Approved");
    expect(when()).toEqual({ field: "status", value: "Approved" });
    choose(FIELDS, "Total");
    typeIn("Value of Total", "250.5");
    expect(when()).toEqual({ field: "total", value: 250.5 });
    // A text that is no number goes out as no value, so the save refuses it.
    typeIn("Value of Total", "12x");
    expect(when()).toEqual({ field: "total", value: "" });
    choose(FIELDS, "Paid");
    choose("Value of Paid", "No");
    expect(when()).toEqual({ field: "paid", value: false });
    choose("Value of Paid", "Yes");
    expect(when()).toEqual({ field: "paid", value: true });
    choose(FIELDS, "Due");
    typeIn("Value of Due", "2026-12-25");
    expect(when()).toEqual({ field: "due", value: "2026-12-25" });
    // An option that looks like a number stays text.
    choose(FIELDS, "Size");
    choose("Value of Size", "5");
    expect(when()).toEqual({ field: "size", value: "5" });
    choose(FIELDS, "Each change");
    expect(when()).toBeUndefined();
  });

  it("keeps the value at a pick of the same field", async () => {
    await open([stored({ field: "status", value: "Approved" })]);
    choose(FIELDS, "Status");
    expect(when()).toEqual({ field: "status", value: "Approved" });
  });

  it("gives the focus back to the list after a choice and after Escape", async () => {
    await open([stored()]);
    choose(FIELDS, "Status");
    expect(active()).toBe(all(FIELDS)[0]);
    choose("Value of Status", "Approved");
    expect(active()).toBe(all("Value of Status")[0]);
    for (const list of [FIELDS, "Value of Status"]) {
      press(all(list)[0]);
      expect(active().getAttribute("role")).toBe("option");
      key("Escape");
      expect(miniDocument.querySelectorAll('[role="option"]')).toEqual([]);
      expect(active()).toBe(all(list)[0]);
    }
  });

  it("gives the focus to the list of fields after the condition is removed", async () => {
    await open([stored({ field: "stage", value: "Won" })]);
    press(button("Remove the condition"));
    expect(when()).toBeUndefined();
    expect(active()).toBe(all(FIELDS)[0]);
  });

  it("gives the focus back each time that a condition of one event is removed", async () => {
    // "Won" is no value of Status any more, and a pick of another list keeps the condition.
    await open([stored({ field: "status", value: "Won" })]);
    press(button("Remove the condition"));
    expect(active()).toBe(all(FIELDS)[0]);
    choose(FIELDS, "Status");
    choose("Studio event", "Record deleted");
    press(button("Remove the condition"));
    expect(when()).toBeUndefined();
    expect(active()).toBe(all("Kind of record that starts the workflow")[0]);
    choose("Studio event", "Record updated");
    choose(FIELDS, "Status");
    choose("Studio event", "Record deleted");
    press(button("Remove the condition"));
    expect(active()).toBe(all("Kind of record that starts the workflow")[0]);
  });

  it("gives the focus to the last list of the event when that takes no condition", async () => {
    await open([stored({ field: "status", value: "Approved" }, "studio.record.deleted")]);
    press(button("Remove the condition"));
    expect(all(FIELDS)).toEqual([]);
    expect(active()).toBe(all("Kind of record that starts the workflow")[0]);
  });
});
