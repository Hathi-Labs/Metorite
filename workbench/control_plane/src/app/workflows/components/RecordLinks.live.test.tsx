/**
 * BRAIN-5g-2 fence, the controls at work: the owner takes a linked CRM record
 * from the list, the form says what is copied, and the save holds the link and
 * no id. Mutations (each was run, and each turned this file red):
 * M34. Drop `linkNote` from `RecordValues.tsx`: "takes the customer of the record".
 * M35. Drop the `description` of the option: the same case.
 * M36. Drop `LINK_READERS`: the same case.
 */
import { MiniEvent, miniDocument, type MiniElement } from "@/lib/testing/miniDom";

import { readFileSync } from "node:fs";
import { act, createElement, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { clearAll, put } from "@/lib/dataCache";
import type { PackageDetail } from "@/lib/studio/realDoor";

import type { WriterRole } from "../lib/studioWrite";
import type { RecordWrite, TriggerSpec } from "../lib/types";
import StudioWriteForm from "./StudioWriteForm";

const read = (name: string) => JSON.parse(readFileSync(new URL(`../lib/${name}`, import.meta.url), "utf8"));
const SRC = "11111111-1111-4111-8111-111111111111";
const PAY = "22222222-2222-4222-8222-222222222222";
const FIRM = "33333333-3333-4333-8333-333333333333";
const recordWrite: RecordWrite = {
  open_cards_max: 5, blocked: null, values: read("recordValues.json").values, secret_names: read("hiddenFields.json").names,
};
const f = (key: string, label: string, to: string | null, more: object = {}) => ({
  key, type: to ? "relation" : "text", label, required: false, many: false, options: null, to, hot: false, ...more,
});
const app = (id: string, name: string, object: string, label: string, fields: object[]) => ({
  id, name, access: "owner", views: [], pages: [], nav: [], objectNames: [object],
  actions: [{ id: "add", uses: `object:${object}.create` }],
  objects: [{ id: `o-${object}`, name: object, label, rules: [], fields }],
}) as unknown as PackageDetail;
const CLAIMS = app(SRC, "Expenses", "claim", "Claim", [
  f("need", "Need", null), f("customer", "Customer", "crm.account"), f("contact", "Contact", "crm.contact"),
  f("firms", "Firms", "crm.company", { many: true }), f("job", "Job", "task"),
]);
const PAYMENTS = app(PAY, "Payments", "payment", "Payment", [f("payer", "Payer", "crm.company"), f("note", "Note", null)]);
const triggers: TriggerSpec[] = [{
  kind: "event", enabled: true, config: { source: "studio", event_type: "studio.record.updated", filter: { package_id: SRC, object: "claim" } },
}];
const source = { package_id: SRC, object: "claim" };
const step = (data: object) => ({ package_id: PAY, action: "add", data, ...(Object.keys(data).length ? { source } : {}) });
const TAKEN = "{{trigger.record.customer}}";

let root: Root | null;
let now: Record<string, unknown>;
const form = (config: Record<string, unknown>, onConfig: (p: Record<string, unknown>) => void, role: WriterRole, rw: RecordWrite | null) =>
  createElement(StudioWriteForm, {
    nodeId: "w", config, onConfig, role, ownerEmail: "ravi@acme.test", recordWrite: rw, triggers,
    nodes: [{ id: "a", type: "approval" }, { id: "w", type: "studio_write" }], edges: [{ source: "a", target: "w" }],
  });
async function open(start: Record<string, unknown>, role: WriterRole = "owner", rw: RecordWrite | null = recordWrite) {
  now = start;
  function Host() {
    const [config, set] = useState(start);
    return form(config, (patch) => { now = { ...now, ...patch }; set(now); }, role, rw);
  }
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
  await act(async () => root!.render(createElement(Host)));
}
const text = () => String(miniDocument.body.textContent);
const saved = () => JSON.parse(JSON.stringify(now));
const press = (el: MiniElement) => act(() => el.press());
const options = () => miniDocument.querySelectorAll('[role="option"]');
const list = (label: string) => miniDocument.querySelectorAll(`[aria-label="Where ${label} comes from"]`);
const save = () => act(() => { miniDocument.querySelectorAll("form")[0].dispatchEvent(new MiniEvent("submit")); });

beforeEach(() => {
  clearAll();
  root = null;
  vi.stubGlobal("fetch", () => new Promise(() => {}));
  put("/api/studio/packages", [{ id: PAY, name: "Payments", status: "draft" }]);
  put(`/api/studio/packages/${PAY}`, PAYMENTS);
  put(`studio:workflow-value-sources:${SRC}`, { [SRC]: CLAIMS });
});
afterEach(() => {
  if (root) act(() => root!.unmount());
  vi.unstubAllGlobals();
  clearAll();
});

describe("a linked CRM record in the form of the step", () => {
  it("takes the customer of the record, and says what is copied", async () => {
    await open(step({}));
    press(list("Payer")[0]);
    // The contact, the many companies and the task are no payer.
    expect(options().map((o) => o.textContent)).toEqual([
      "Fixed value", "CustomerThe same company. The card shows the name."]);
    press(options()[1]);
    expect(text()).toContain("Customer (the same company)");
    expect(text()).toContain("From the Claim in Expenses that starts the workflow");
    expect(text()).toContain("The approval card shows the name of the company before you say yes.");
    expect(text()).toContain("shows only to a person who may open it in the CRM");
    save();
    expect(saved()).toEqual(step({ payer: TAKEN }));
  });

  it("says nothing of the CRM for a plain value", async () => {
    await open(step({ note: "{{trigger.record.need}}" }));
    expect(text()).toContain("People who can read Payments can then read these values");
    expect(text()).not.toContain("CRM");
  });

  it("shows why a stored link no longer fits, and saves nothing until the owner repairs it", async () => {
    const start = step({ payer: "{{trigger.record.contact}}" });
    await open(start);
    expect(text()).toContain("Contact links to a contact, and this field links to a company.");
    expect(text()).not.toContain("Contact (the same");
    save();
    expect(saved()).toEqual(start);
    press(list("Payer")[0]);
    press(options()[1]);
    save();
    expect(saved()).toEqual(step({ payer: TAKEN }));
  });

  it("goes back to a fixed company, and drops the source", async () => {
    await open(step({ payer: TAKEN }));
    press(list("Payer")[0]);
    press(options()[0]);
    expect(text()).not.toContain("the same company");
    save();
    expect(saved()).toEqual(step({}));
  });

  it("offers no link when the gateway sends no kinds", async () => {
    const old = { ...recordWrite.values!, links: undefined };
    await open(step({}), "owner", { ...recordWrite, values: old });
    expect([list("Payer").length, list("Note").length]).toEqual([0, 1]);
  });

  it("gives another member words, and no control and no id", () => {
    const html = renderToStaticMarkup(form(step({ payer: TAKEN, firm: { id: FIRM } }), () => {}, "other", recordWrite));
    expect(html).toContain("Taken from the field &quot;customer&quot; of the record that starts the workflow");
    for (const never of [SRC, PAY, FIRM, "trigger.record", "<button", "<input"]) expect(html).not.toContain(never);
  });

  it("changes nothing with the flag off", () => {
    const draw = (rw: RecordWrite | null) => renderToStaticMarkup(form(step({}), () => {}, "owner", rw));
    expect(draw(null)).not.toContain("comes from");
    expect(draw({ ...recordWrite, values: undefined })).not.toContain("comes from");
  });
});
