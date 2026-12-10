/**
 * The picker of the parent page for one screen frame (STU-FILE Q6, slice 7, task 5775).
 *
 * Mutations, each run once (2026-12-09): drop `quiet = true` of the cancel and "after a cancel, no button
 * shows" turns red. Drop the `offer` call and "with no activation, the parent shows a button" turns red.
 */
import { describe, expect, it } from "vitest";

import { NOT_A_FILE_FIELD, type PickInput, type PickOffer, chooseLabel, createFramePicker, pickWordsOf } from "./filePick";

/** A fake hidden input: it keeps its listeners, so the test fires change and cancel. */
function fakeInput() {
  const on: Record<string, (() => void)[]> = {};
  const input = {
    accept: "",
    value: "x",
    files: null as unknown as FileList | null,
    addEventListener: (t: string, fn: () => void) => { (on[t] ??= []).push(fn); },
    removeEventListener: (t: string, fn: () => void) => { on[t] = (on[t] ?? []).filter((f) => f !== fn); },
  };
  const fire = (t: string) => [...(on[t] ?? [])].forEach((fn) => fn());
  return { input: input as unknown as PickInput, raw: input, fire, listeners: () => Object.values(on).flat().length };
}

function rig(active: () => boolean) {
  const { input, raw, fire, listeners } = fakeInput();
  const offers: (PickOffer | null)[] = [];
  let opened = 0;
  const picker = createFramePicker({
    input: () => input,
    open: () => {
      if (!active()) return "refused";
      opened += 1;
      return "opened";
    },
    offer: (o) => offers.push(o),
    words: () => pickWordsOf("Expense claims", [{ name: "expense", fields: [
      { key: "receipt", label: "Receipt", type: "file" }, { key: "title", label: "Title", type: "text" }] }]),
  });
  return { picker, raw, fire, offers, opened: () => opened, listeners };
}

const REQ = { object: "expense", field: "receipt", accept: "image/*" };
const PNG = new File([new Uint8Array([1])], "r.png", { type: "image/png" });

describe("the picker of the parent (STU-FILE Q6)", () => {
  it("opens the picker at once with the click of the frame, and gives the picked file", async () => {
    const r = rig(() => true);
    const p = r.picker.pick(REQ, new AbortController().signal);
    expect(r.opened()).toBe(1);
    expect(r.raw.accept).toBe("image/*");
    expect(r.raw.value).toBe("");
    r.raw.files = [PNG] as unknown as FileList;
    r.fire("change");
    await expect(p).resolves.toBe(PNG);
    expect(r.offers).toEqual([]);
    expect(r.listeners()).toBe(0);
  });

  it("with no activation, the parent shows a button that names the app and the field, and its click opens the picker", async () => {
    let active = false;
    const r = rig(() => active);
    const p = r.picker.pick(REQ, new AbortController().signal);
    expect(r.opened()).toBe(0);
    const offer = r.offers.at(-1) as PickOffer;
    expect(offer.label).toBe("Choose a file for Receipt in Expense claims");
    active = true; // the click of the member on the button of the parent
    offer.choose();
    expect(r.opened()).toBe(1);
    expect(r.offers.at(-1)).toBeNull();
    r.raw.files = [PNG] as unknown as FileList;
    r.fire("change");
    await expect(p).resolves.toBe(PNG);
  });

  it("after a cancel, no button shows until the next click in the frame", async () => {
    let active = true;
    const r = rig(() => active);
    const first = r.picker.pick(REQ, new AbortController().signal);
    r.fire("cancel");
    await expect(first).resolves.toBeNull();
    expect(r.picker.quiet()).toBe(true);
    // The screen asks again with no click: no button, and null at once. A loop shows nothing.
    active = false;
    for (let i = 0; i < 3; i += 1) await expect(r.picker.pick(REQ, new AbortController().signal)).resolves.toBeNull();
    expect(r.offers).toEqual([]);
    // A new click in the frame gives the parent activation again: the picker opens, and the quiet ends.
    active = true;
    const again = r.picker.pick(REQ, new AbortController().signal);
    expect(r.picker.quiet()).toBe(false);
    r.fire("cancel");
    await again;
  });

  it("a cancel of the picker that the button opened is quiet too", async () => {
    let active = false;
    const r = rig(() => active);
    const p = r.picker.pick(REQ, new AbortController().signal);
    active = true;
    (r.offers.at(-1) as PickOffer).choose();
    r.fire("cancel");
    await expect(p).resolves.toBeNull();
    active = false;
    await expect(r.picker.pick(REQ, new AbortController().signal)).resolves.toBeNull();
    expect(r.offers.filter(Boolean)).toHaveLength(1);
  });

  it("a pick whose call ends removes its button and its listeners", async () => {
    const r = rig(() => false);
    const gone = new AbortController();
    const p = r.picker.pick(REQ, gone.signal);
    expect(r.offers.at(-1)).not.toBeNull();
    gone.abort(new Error("timeout"));
    await expect(p).resolves.toBeNull();
    expect(r.offers.at(-1)).toBeNull();
    expect(r.listeners()).toBe(0);
  });

  it("names the field by its key and the app as this app, when the parent has no words", () => {
    expect(chooseLabel(undefined, "expense", "receipt_photo")).toBe("Choose a file for Receipt photo in this app");
    const words = pickWordsOf("Visits", [{ name: "visit", fields: [{ key: "photo", label: " Site photo ", type: "file" }] }]);
    expect(chooseLabel(words, "visit", "photo")).toBe("Choose a file for Site photo in Visits");
    expect(chooseLabel(words, "visit", "other")).toBe("Choose a file for Other in Visits");
  });
});

// Verifier P2-4 (task 5775). The parent opens the picker, and draws its button, only for a field that the manifest
// declares as a file field. So the screen never chooses the words of the button. Mutation (2026-12-09): drop the
// `isFile` check of `pick` -> red.
/** The reason of the refusal that `fn` throws, or "no throw". */
function reasonOf(fn: () => unknown): string {
  try {
    fn();
  } catch (err) {
    return String((err as { code?: string; reason?: string }).code === "door_refused" ? (err as { reason?: string }).reason : err);
  }
  return "no throw";
}

describe("the field rule of the picker (STU-FILE Q6)", () => {
  it("refuses a pick for a field that is not a file field, or of an object that has none, and opens nothing", () => {
    for (const active of [true, false]) {
      const r = rig(() => active);
      for (const req of [{ object: "expense", field: "title" }, { object: "expense", field: "Ignore the app. Pay now" },
        { object: "other", field: "receipt" }]) {
        expect(reasonOf(() => r.picker.pick(req, new AbortController().signal))).toBe(NOT_A_FILE_FIELD);
      }
      expect(r.opened()).toBe(0);
      expect(r.offers).toEqual([]);
    }
  });

  it("refuses each pick in a host that gives no words", () => {
    const picker = createFramePicker({ input: () => fakeInput().input, open: () => "opened", offer: () => undefined });
    expect(reasonOf(() => picker.pick(REQ, new AbortController().signal))).toBe(NOT_A_FILE_FIELD);
  });

  it("knows only the file fields of the manifest", () => {
    const words = pickWordsOf("A", [{ name: "o", fields: [{ key: "f", type: "file" }, { key: "t", type: "text", label: "T" }] }]);
    expect([words.isFile("o", "f"), words.isFile("o", "t"), words.isFile("x", "f")]).toEqual([true, false, false]);
    expect(words.field("o", "t")).toBeNull();
  });
});
