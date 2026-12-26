/**
 * BRAIN-5f-2 fence: what the trigger panel draws for a condition, by member and
 * by flag. Mutations (each was run, and each turned this file red):
 * M8. Draw the condition with no `recordWrite.condition`: "is as before with the flag off".
 * M9. Draw the controls for a member who is not the owner: "gives another member the words and no control".
 * M10. Drop the button, or the reason, of a misfit: "shows why a stored condition no longer fits, and how to remove it".
 * M11. Drop `published`, or `endsWaitingCards`, from the note: "warns about the cards that wait".
 */
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it } from "vitest";

import { clearAll, put } from "@/lib/dataCache";

import { EVENT_HINT, WAITING_NOTE } from "../lib/recordCondition";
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
    f("status", "select", "Status", { options: ["Pending", "Approved"] }), f("note", "text", "Note"), f("paid", "checkbox", "Paid")] }],
};
const trig = (when?: unknown, type = "studio.record.updated"): TriggerSpec => ({
  kind: "event", enabled: true, config: { source: "studio", event_type: type, filter: { package_id: A, object: "claim", ...(when ? { when } : {}) } },
});
const APPROVED = { field: "status", value: "Approved" };
const html = (t: TriggerSpec, props: Partial<Parameters<typeof TriggerPanel>[0]> = {}, app: unknown = APP) => {
  clearAll();
  put("/api/studio/packages?scope=seen", [{ id: A, name: "Expenses", mine: true }]);
  if (app) put(`/api/studio/packages/${A}`, app);
  return renderToStaticMarkup(createElement(TriggerPanel, {
    triggers: [t], published: true, onChange: () => {}, onClose: () => {}, studioPicker: true, recordWrite, ...props }))
    .replaceAll("&quot;", '"');
};
const words = (out: string) => out.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
afterEach(() => clearAll());

describe("the condition in the trigger panel (BRAIN-5f-2)", () => {
  it("reads as a sentence for the owner", () => {
    expect(words(html(trig()))).toContain("Starts on Each change");
    expect(words(html(trig(APPROVED)))).toContain("Only when Status becomes Approved");
    // Then "each change starts it" is not true, so the panel does not say it.
    expect(html(trig(APPROVED))).not.toContain("Starts the workflow when a Studio record changes.");
    expect(html(trig())).toContain("Starts the workflow when a Studio record changes. Only the author");
    expect(words(html(trig(APPROVED, "studio.record.created")))).toContain("Only when Status is Approved");
    expect(words(html(trig({ field: "paid", value: true })))).toContain("becomes Yes");
    expect(html(trig({ field: "note", value: "Bolts" }))).toMatch(/aria-label="Value of Note"[^>]*value="Bolts"/);
    expect(words(html(trig({ field: "status", value: "" })))).toContain("The trigger does not save without it.");
  });

  it("is as before with the flag off, with a stored condition too", () => {
    const old = { ...recordWrite, condition: undefined };
    for (const t of [trig(), trig(APPROVED)]) {
      for (const off of [html(t, { studioPicker: false, recordWrite: undefined }), html(t, { recordWrite: old })]) {
        expect(off).not.toMatch(/Only when|Starts on|data-condition/);
      }
      expect(html(t, { studioPicker: false, recordWrite: undefined })).toBe(html(trig(), { studioPicker: false, recordWrite: undefined }));
    }
  });

  it("gives another member the words and no control", () => {
    const out = html(trig(APPROVED), { studioPicker: false });
    expect(words(out)).toContain("Only when the field “status” becomes “Approved”.");
    expect(out).not.toMatch(/data-condition=""|Remove the condition|Value of/);
    expect(html(trig(), { studioPicker: false })).not.toContain("data-condition-text");
  });

  it("shows why a stored condition no longer fits, and how to remove it", () => {
    const gone = html(trig({ field: "stage", value: "Won" }));
    expect(words(gone)).toContain("The Claim has no field “stage” now.");
    expect(words(gone)).toContain("Change to Pick another field");
    expect(gone).not.toContain(WAITING_NOTE);
    expect(gone).toContain("Remove the condition");
    const lost = html(trig({ field: "status", value: "Signed off" }));
    expect(words(lost)).toContain("“Signed off” is not a value of Status now.");
    expect(lost).toMatch(/aria-invalid="true"[^>]*aria-label="Value of Status"/);
    expect(lost).toContain("Remove the condition");
    expect(html(trig(APPROVED))).not.toContain("Remove the condition");
    // A form that nobody can read: one sentence, once.
    const odd = html(trig("Approved"));
    expect(odd.split("cannot read").length).toBe(2);
    expect(odd).toContain("Remove the condition");
    // While the app is not read, the condition shows as words, and nobody calls it wrong.
    const early = html(trig(APPROVED), {}, null);
    expect(words(early)).toContain("Only when the field “status” becomes “Approved”.");
    expect(early).not.toContain("Remove the condition");
  });

  it("offers no condition where the gateway takes none, and says how to get one", () => {
    expect(html(trig(undefined, ""))).toContain(EVENT_HINT);
    for (const out of [html(trig(undefined, "")), html(trig(undefined, "studio.record.deleted"))]) expect(out).not.toContain("Starts on");
    expect(html(trig(undefined, "studio.record.deleted"))).not.toContain(EVENT_HINT);
  });

  it("warns about the cards that wait, only when a live version can have one", () => {
    expect(html(trig(APPROVED))).toContain(WAITING_NOTE);
    expect(html(trig(APPROVED), { published: false })).not.toContain(WAITING_NOTE);
    expect(html(trig())).not.toContain(WAITING_NOTE);
    // Another event with no condition hears the same change, so each card writes.
    expect(html(trig(APPROVED), { triggers: [trig(APPROVED), { ...trig(), id: "plain" }] })).not.toContain(WAITING_NOTE);
    expect(html(trig(APPROVED), { triggers: [trig(APPROVED), { ...trig(undefined, "studio.record.created"), id: "plain" }] })).toContain(WAITING_NOTE);
  });
});
