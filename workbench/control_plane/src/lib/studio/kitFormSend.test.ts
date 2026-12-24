/**
 * STU-L4b-2 rework (task 5070). What a Form in the frame of a custom screen does with each
 * answer of the STU-L1c write door.
 *
 * In the frame, `run` of `frameDoor()` calls `cc.door.run`. The parent asks the member on a
 * card, and `cc.door.run` answers only after Approve, a Decline or the end of the wait. The frame
 * never sees the 202 itself. This file drives the real `frameDoor()` over a stub of `window.cc`,
 * and then the real `sendRecord` and `afterSend` of the Form. The member reads "Saved" only for
 * a write that ran, and each other answer shows its sentence and keeps the values.
 *
 * It also holds what the record carries for a read-only relation. An edit sends the stored value,
 * unchanged. A relation with no stored link sends no key. A create sends no relation key. A
 * stored value in a shape that the check refuses stops the send. So a save from the frame never
 * wipes or changes a stored link.
 *
 * The browser half (one `door.run` for each submit, none on a second Enter while it waits) is
 * `e2e/studio-kit-frame.spec.ts`.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it } from "vitest";

import { FormView } from "@/components/studio/StudioForm";

import { STUDIO_CODE_ERRORS } from "./codeErrors";
import { WAITING_SENTENCE } from "./doorWords";
import type { FieldSpec } from "./fieldCheck";
import { afterSend, checkForm, initialDrafts, sendRecord } from "./formModel";

const FIELDS: FieldSpec[] = [
  { key: "title", type: "text", label: "Title", required: true },
  { key: "customer", type: "relation", label: "Customer", to: "customer" },
  { key: "sites", type: "relation", label: "Sites", to: "site", many: true },
  { key: "account", type: "relation", label: "Account", to: "crm.company" },
];

const g = globalThis as unknown as { window?: unknown };
const before = g.window;
afterEach(() => {
  g.window = before;
});

/** A frame door whose `cc.door.run` gives `answer`, and the list of the calls it got. */
async function frame(answer: () => Promise<unknown>) {
  const { frameDoor } = await import("./screenRuntime");
  const runs: unknown[][] = [];
  g.window = { cc: { door: { read: async () => [], run: (...a: unknown[]) => { runs.push(a); return answer(); } } } };
  return { door: frameDoor(), runs };
}

/** A refusal of the SDK, as `ccBridge.ts` rejects it: the code sentence, the code and the reason. */
const refused = (code: keyof typeof STUDIO_CODE_ERRORS, reason?: string) => async () => {
  throw Object.assign(new Error(STUDIO_CODE_ERRORS[code]), { code, ...(reason ? { reason } : {}) });
};

/** One submit of a good form, as `StudioForm.submit` makes it. */
async function submit(answer: () => Promise<unknown>) {
  const { door, runs } = await frame(answer);
  const initial = { title: "Pump service", customer: { id: "rec-acme" } };
  const drafts = initialDrafts(FIELDS, initial);
  const check = checkForm(FIELDS, drafts, initial);
  if (!check.ok) throw new Error("the form must pass its check");
  const out = await sendRecord(door, "object:visit.update", check.value, { current: false }, { id: "v1" });
  if (out.kind !== "sent") throw new Error("the send must go");
  return { runs, shown: afterSend(FIELDS, drafts, out, { savedMessage: "Saved", reset: false }), drafts };
}

// The first test draws the kit Form for the first time, which takes several seconds on a busy machine (task 5554).
describe("a Form in the frame reads 'Saved' only for a write that ran (STU-L1c)", { timeout: 30_000 }, () => {
  it("toasts Saved after Approve, when the spend ran", async () => {
    const { runs, shown } = await submit(async () => ({ ok: true, data: { record: { id: "v1" } } }));
    expect(runs).toHaveLength(1);
    expect(runs[0][0]).toBe("object:visit.update");
    expect(shown.toast).toBe("Saved");
    expect(shown.status).toBeNull();
  });

  // Each answer that saves nothing. Mutation: let `afterSend` toast for a failure -> red.
  const failures: [string, () => Promise<unknown>, string][] = [
    ["a Decline", refused("door_refused", "The member declined this change."), "The member declined this change."],
    ["a viewer of an install", refused("door_refused", "You can read this app. Only its owner can change it."),
      "You can read this app. Only its owner can change it."],
    ["an org with no approval cards", refused("door_refused", "This app cannot ask for an approval here."),
      "This app cannot ask for an approval here."],
    ["a host with no ask handler", refused("door_refused", "This screen cannot ask for a change here."),
      "This screen cannot ask for a change here."],
    ["an approval that is no longer valid", refused("door_refused", "This approval is no longer valid, so make the change again."),
      "This approval is no longer valid, so make the change again."],
    ["the end of the 300 s wait", refused("timeout"), STUDIO_CODE_ERRORS.timeout],
    ["a second open card", refused("runtime_busy"), STUDIO_CODE_ERRORS.runtime_busy],
    ["a lost bridge", async () => { throw new Error("The screen has no bridge."); }, "The screen has no bridge."],
  ];
  for (const [name, answer, words] of failures) {
    it(`shows the sentence of ${name}, keeps the values, and never says Saved`, async () => {
      const { runs, shown, drafts } = await submit(answer);
      expect(runs).toHaveLength(1);
      expect(shown.toast).toBeNull();
      expect(shown.status).toEqual({ ok: false, text: words });
      expect(shown.status?.text).not.toMatch(/saved/i);
      expect(shown.drafts).toEqual(drafts);
    });
  }

  it("never takes the waiting sentence of a 202 as a save", async () => {
    const { shown } = await submit(async () => ({ ok: false, message: WAITING_SENTENCE }));
    expect(shown.toast).toBeNull();
    expect(shown.status).toEqual({ ok: false, text: WAITING_SENTENCE });
  });
});

describe("a send from the frame never wipes or changes a stored relation", () => {
  // The store keeps a relation as `{id}`, and a read gives it so (`flattenRecords` of `realDoor.ts`).
  const stored = {
    title: "Pump service",
    customer: { id: "rec-acme" },
    sites: [{ id: "rec-north" }, { id: "rec-block" }],
  };

  it("an edit sends each stored link as it came, and no key for a relation with no link", () => {
    const check = checkForm(FIELDS, initialDrafts(FIELDS, stored), stored);
    expect(check.ok && check.value).toEqual({
      title: "Pump service",
      customer: { id: "rec-acme" },
      sites: [{ id: "rec-north" }, { id: "rec-block" }],
    });
  });

  it("an edit with a stored link in another shape sends nothing, so it changes nothing", () => {
    // The check refuses it under the read-only field. Nothing goes to the door.
    for (const customer of ["rec-acme", { id: "rec-acme", name: "Acme Plant" }]) {
      const odd = { title: "Pump service", customer };
      const check = checkForm(FIELDS, initialDrafts(FIELDS, odd), odd);
      expect(check).toEqual({ ok: false, errors: { customer: "Choose a linked record." }, first: "customer" });
    }
  });

  it("a create sends no relation key, so it links nothing", () => {
    const check = checkForm(FIELDS, { ...initialDrafts(FIELDS), title: "New visit" });
    expect(check.ok && check.value).toEqual({ title: "New visit" });
  });
});

describe("the app form keeps its markup (fix round)", () => {
  // The app module of `formPicker.ts` has no wait, so the lock of the frame draws nothing here.
  it("draws no fieldset and no disabled control while it sends", () => {
    const html = renderToStaticMarkup(createElement(FormView, {
      fields: FIELDS, drafts: initialDrafts(FIELDS), errors: {}, formId: "f", submitting: true,
      onDraft: () => undefined, onBlur: () => undefined, onSubmit: () => undefined,
    }));
    expect(html).not.toContain("<fieldset");
    expect(html).not.toContain("aria-busy");
    expect(html).toMatch(/<input id="f-title"(?![^>]*disabled="")[^>]*>/);
    expect(html).toContain('type="submit"');
  });
});
